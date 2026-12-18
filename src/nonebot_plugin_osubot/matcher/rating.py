from nonebot.internal.adapter import Event
from nonebot_plugin_alconna import UniMessage

from .registration import CommandArgs, osu_command
from .map_context import get_last_rating_id, remember_match
from ..draw.rating import draw_rating
from ..rating_query import parse_rating_query
from ..exceptions import NetworkError

rating = osu_command("rating", aliases={"mra", "rt"})


@rating.handle()
async def _(event: Event, arg: CommandArgs):
    try:
        arg, options = parse_rating_query(arg.extract_plain_text().strip(), get_last_rating_id(event))
        img = await draw_rating(arg, **options)
    except (ValueError, NetworkError) as exc:
        await rating.finish(str(exc))
    except (KeyError, TypeError):
        await rating.finish("多人房返回的数据不完整，无法计算评分")
    remember_match(event, arg)
    await UniMessage.image(raw=img).finish(reply_to=True)
