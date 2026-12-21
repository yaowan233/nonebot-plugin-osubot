import re
from io import BytesIO
from contextlib import nullcontext

from nonebot.internal.adapter import Event
from nonebot_plugin_alconna import UniMessage

from .registration import CommandArgs, osu_command
from .map_context import resolve_map_id, remember_map, score_map_query
from ..utils import extract_beatmap_id
from ..info import get_bg
from ..exceptions import NetworkError

getbg = osu_command("getbg", aliases={"gb", "bg"})


@getbg.handle()
async def _get_bg(event: Event, bg: CommandArgs):
    raw = bg.extract_plain_text().strip()
    targets = re.split(r"[\s,，、]+", raw) if raw else [await resolve_map_id(event)]
    if not targets[0]:
        await UniMessage.text("请输入需要提取BG的地图ID，或先查询一张谱面").finish(reply_to=True)
    ids = list(dict.fromkeys(extract_beatmap_id(item) or item for item in targets))
    if not all(value.isdecimal() and int(value) > 0 for value in ids):
        await UniMessage.text("请提供有效的谱面编号或链接，用空格分隔").finish(reply_to=True)
    message = UniMessage()
    with score_map_query(event) if raw else nullcontext() as request:
        if request and len(ids) == 1:
            request.select(ids[0])
        last_success = None
        for bid in ids:
            try:
                image = await get_bg(bid)
            except NetworkError as error:
                message += UniMessage.text(f"获取图片时 {error}" if len(ids) == 1 else f"谱面 {bid}：{error}\n")
                continue
            buf = BytesIO()
            image.convert("RGB").save(buf, "jpeg")
            message += UniMessage.image(raw=buf)
            last_success = bid
        if request and last_success:
            remember_map(event, last_success, request=request)
    await message.finish(reply_to=True)
