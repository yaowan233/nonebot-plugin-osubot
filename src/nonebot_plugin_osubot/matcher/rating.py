from nonebot.internal.adapter import Event
from nonebot_plugin_alconna import UniMessage

from .registration import CommandArgs, osu_command
from .map_context import get_last_match_id, remember_match
from ..draw.rating import draw_rating

rating = osu_command("rating", aliases={"mra", "rt"})


@rating.handle()
async def _(event: Event, arg: CommandArgs):
    arg = arg.extract_plain_text().strip() or get_last_match_id(event)
    if not arg or not arg.isdigit():
        await rating.finish("请输入比赛/多人房 ID，例如：/mra 3985712")
    img = await draw_rating(arg)
    remember_match(event, arg)
    await UniMessage.image(raw=img).finish(reply_to=True)
