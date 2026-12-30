from nonebot.typing import T_State
from nonebot_plugin_alconna import UniMessage

from .registration import osu_command
from ..draw.bp_fix import draw_bp_fix
from ..exceptions import NetworkError
from ..utils import NGM
from .utils import split_msg


bp_fix = osu_command("fix", aliases={"bf", "bpf", "bpfix", "理论fc"})


@bp_fix.handle(parameterless=[split_msg()])
async def _bp_fix(state: T_State):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    page = int(state["target"] or 1)
    if page < 1 or state["mods"] or state["query"] or state["range"]:
        await UniMessage.text("BP Fix 支持玩家、模式和页码，例如 /bf peppy:o #2").finish(reply_to=True)
    try:
        data = await draw_bp_fix(
            state["user"],
            state["is_lazer"],
            NGM[state["mode"]],
            state["source"],
            **({"page": page} if page != 1 else {}),
        )
    except NetworkError as error:
        await UniMessage.text(f"在分析用户：{state['username']} {NGM[state['mode']]} 模式 BP Fix 时 {error}").finish(
            reply_to=True
        )
    await UniMessage.image(raw=data).finish(reply_to=True)
