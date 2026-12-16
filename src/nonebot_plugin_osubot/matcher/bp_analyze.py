from nonebot.typing import T_State
from nonebot_plugin_alconna import UniMessage

from .registration import osu_command
from ..utils import NGM
from ..mods import clock_rate
from .utils import split_msg
from ..api import get_server, get_user_scores
from ..exceptions import NetworkError
from ..server import ServerFeature
from ..draw.score import cal_score_info
from ..draw.echarts import build_bpa_data, draw_bpa_plot

bp_analyze = osu_command("bpa", aliases={"ba", "bp分析"})


@bp_analyze.handle(parameterless=[split_msg()])
async def _(state: T_State):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    uid = state["user"]
    try:
        score_ls = await get_user_scores(
            uid, NGM[state["mode"]], "best", state["source"], legacy_only=not state["is_lazer"]
        )
    except NetworkError as e:
        await UniMessage.text(f"在查找用户：{state['username']} {NGM[state['mode']]}模式时 {str(e)}").finish(
            reply_to=True
        )
    server = get_server(state["source"])
    for score in score_ls:
        if not state["is_lazer"] or not server.supports(ServerFeature.SCORE_VERSION):
            score.mods = [mod for mod in score.mods if mod.acronym != "CL"]
        rate = clock_rate(score.mods)
        if score.beatmap and rate != 1:
            score.beatmap.total_length /= rate
            if getattr(score.beatmap, "bpm", None):
                score.beatmap.bpm *= rate
    if server.supports(ServerFeature.LEGACY_SCORE_RULES):
        score_ls = [cal_score_info(state["is_lazer"], score, state["source"]) for score in score_ls]
    data = await build_bpa_data(score_ls, state["source"], user_id=uid, mode=NGM[state["mode"]])
    name = f"{state['username']} {NGM[state['mode']]} 模式"
    byt = await draw_bpa_plot(
        name,
        username=state["username"],
        mode=NGM[state["mode"]],
        user_id=uid,
        source=state["source"],
        **data,
    )
    await UniMessage.image(raw=byt).finish(reply_to=True)
