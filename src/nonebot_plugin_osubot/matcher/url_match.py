from nonebot import get_driver
from nonebot.rule import regex
from nonebot.params import RegexGroup
from nonebot.internal.adapter import Event
from nonebot_plugin_alconna import UniMessage

from .registration import osu_event
from .map_context import map_selection
from ..api import osu_api
from ..beatmap_validation import SuspiciousBeatmapError
from ..draw import draw_bmap_info, draw_map_info


async def passive_link(event: Event) -> bool:
    text = event.get_message().extract_plain_text().lstrip()
    return not any(prefix and text.startswith(prefix) for prefix in get_driver().config.command_start)


url_match = osu_event(
    "beatmap_url",
    "message",
    regex(r"https?://osu\.ppy\.sh/(?:(?:beatmapsets/(\d+)(?:#[^/\s]+/(\d+))?)|(?:(?:b|beatmaps)/(\d+)))")
    & passive_link,
    priority=15,
)
url = "https://catboy.best/d/"
url_1 = "https://osu.direct/api/d/"
url_2 = "https://txy1.sayobot.cn/beatmaps/download/novideo/"


@url_match.handle()
async def _url(event: Event, bid: tuple = RegexGroup()):
    set_id, set_map_id, direct_map_id = bid
    beatmap_id = set_map_id or direct_map_id
    try:
        with map_selection(event, beatmap_id, set_id) as selection:
            if beatmap_id:
                if not set_id:
                    map_data = await osu_api("map", map_id=int(beatmap_id))
                    set_id = str(map_data["beatmapset_id"])
                    selection.set_id = set_id
                image = await draw_map_info(beatmap_id, [])
            else:
                image = await draw_bmap_info(set_id)
    except SuspiciousBeatmapError as error:
        await UniMessage.text(str(error)).finish(reply_to=True)
    except Exception:
        return
    url_total = f"镜像站1：{url}{set_id}\n镜像站2：{url_1}{set_id}\n小夜镜像站：{url_2}{set_id}"
    await (UniMessage.image(raw=image) + "\n" + url_total).finish(reply_to=True)
