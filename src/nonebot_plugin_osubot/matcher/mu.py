from nonebot.typing import T_State
from nonebot_plugin_alconna import UniMessage

from .registration import osu_command
from . import utils
from .utils import split_msg
from ..exceptions import NetworkError

mu = osu_command("mu")


async def _profile_link(name: str) -> str:
    rest, selector, player_id = utils.player_selector(name)
    if selector == "invalid" or (selector and rest.strip()):
        return f"玩家编号无效：{name}"
    try:
        if selector == "qq":
            binding = await utils.find_binding("osu", player_id, session_factory=utils.get_session)
            if not binding:
                return f"未绑定账号：{name}"
            uid = binding.osu_id
        elif player_id or name.isdecimal():
            uid = player_id or name
        else:
            uid = await utils.get_uid_by_name(name, "osu")
    except NetworkError:
        return f"没有找到用户：{name}"
    return f"https://osu.ppy.sh/u/{uid}"


@mu.handle(parameterless=[split_msg()])
async def _mu(state: T_State):
    if "profile_targets" in state:
        links = [await _profile_link(name) for name in state["profile_targets"]]
        await UniMessage.text("\n".join(links) or "请输入玩家名或 UID").finish(reply_to=True)
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    await UniMessage.text(f"https://osu.ppy.sh/u/{state['user']}").finish(reply_to=True)
