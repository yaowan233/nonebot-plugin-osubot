from nonebot.params import Depends
from nonebot.typing import T_State
from nonebot.internal.adapter import Event
from nonebot_plugin_alconna import UniMessage

from .registration import osu_command
from ..api import get_server
from ..server import ServerFeature
from ..utils import NGM
from .utils import split_msg
from ..exceptions import NetworkError
from ..draw import draw_bp, draw_score
from .map_context import remember_map, track_score_map

bp = osu_command("bp", aliases={"b", "best", "bestperformance"})
pfm = osu_command("pfm", aliases={"bs", "bplist", "bl", "bests", "bps"})
tbp = osu_command("tbp", aliases={"t", "nb", "todaybp", "todaybest", "tdp"})
first = osu_command("first", aliases={"firsts", "fs", "榜一", "第一名"})


@bp.handle(parameterless=[Depends(track_score_map), split_msg()])
async def _bp(event: Event, state: T_State):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    if not state["range"] and not state["target"] and (state["query"] or state["mods"]):
        state["range"] = "1-200"
    if state["range"]:
        await _pfm(event, state)
        return
    best = state["target"]
    if not best:
        best = "1"
    if not best.isdigit():
        await UniMessage.text("只能接受纯数字的bp参数").finish(reply_to=True)
    best = int(best)
    if best <= 0 or best > 200:
        await UniMessage.text("只允许查询bp 1-200 的成绩").finish(reply_to=True)
    request = state.get("score_map_request")
    try:
        data, map_id, set_id = await draw_score(
            "bp",
            state["user"],
            state["is_lazer"],
            NGM[state["mode"]],
            state["mods"],
            state["query"],
            state["source"],
            best=best,
            return_context=True,
            on_map_selected=request.select if request else None,
        )
    except NetworkError as e:
        mods = f" mod:{state['mods']}" if state["mods"] else ""
        await UniMessage.text(
            f"在查找用户：{state['username']} {NGM[state['mode']]}模式 bp{best}{mods} 时 {str(e)}"
        ).finish(reply_to=True)
    remember_map(event, map_id, set_id, request=request)
    await UniMessage.image(raw=data).finish(reply_to=True)


@pfm.handle(parameterless=[Depends(track_score_map), split_msg()])
async def _pfm(event: Event, state: T_State):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    if not state["range"]:
        filtered = state["query"] or state["mods"]
        state["range"] = "1-200" if filtered else "1-30"
    ls = state["range"].split("-")
    low, high = int(ls[0]), int(ls[1])
    if not 0 < low <= high <= 200:
        await UniMessage.text("仅支持查询bp1-200").finish(reply_to=True)
    request = state.get("score_map_request")
    try:
        data = await draw_bp(
            "bp",
            state["user"],
            state["is_lazer"],
            NGM[state["mode"]],
            state["mods"],
            low,
            high,
            state["day"],
            state["query"],
            state["source"],
            single_if_unique=state["command_name"] in {"b", "bp", "bs", "bestperformance"},
            on_map_selected=request.select if request else None,
        )
        if isinstance(data, tuple):
            data, score = data
            remember_map(event, score.beatmap.id, score.beatmap.set_id, request=request)
    except NetworkError as e:
        mods = f" mod:{state['mods']}" if state["mods"] else ""
        await UniMessage.text(
            f"在查找用户：{state['username']} {NGM[state['mode']]}模式 bp{state['range']}{mods} 时 {str(e)}"
        ).finish(reply_to=True)
    await UniMessage.image(raw=data).finish(reply_to=True)


@tbp.handle(parameterless=[split_msg()])
async def _tbp(state: T_State):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    first_day = 1
    days = int(state["target"] or 1) or 999
    if state["range"]:
        first_day, days = map(int, state["range"].split("-"))
    if not 1 <= first_day <= days <= 999:
        await UniMessage.text("新增 BP 的天数应为 1–999，例如 /t 7").finish(reply_to=True)
    try:
        data = await draw_bp(
            "tbp",
            state["user"],
            state["is_lazer"],
            NGM[state["mode"]],
            state["mods"],
            1,
            200,
            days,
            state["query"],
            state["source"],
            exclude_days=first_day - 1,
        )
    except NetworkError as e:
        mods = f" mod:{state['mods']}" if state["mods"] else ""
        await UniMessage.text(
            f"在查找用户：{state['username']} {NGM[state['mode']]}模式{mods} {days}日内最佳成绩时 {str(e)}"
        ).finish(reply_to=True)
    await UniMessage.image(raw=data).finish(reply_to=True)


@first.handle(parameterless=[split_msg()])
async def _first(state: T_State):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    server = get_server(state["source"])
    if not server.supports(ServerFeature.FIRST_SCORE, server.parse_mode(state["mode"])):
        await UniMessage.text("第一名成绩仅支持 osu! 官网查询").finish(reply_to=True)
    if not state["range"]:
        if state["target"]:
            state["range"] = f"{state['target']}-{state['target']}"
        else:
            state["range"] = "1-200" if state["query"] or state["mods"] else "1-30"
    ls = state["range"].split("-")
    low, high = int(ls[0]), int(ls[1])
    if not 0 < low <= high <= 200:
        await UniMessage.text("仅支持查询第 1-200 条第一名成绩").finish(reply_to=True)
    try:
        data = await draw_bp(
            "firsts",
            state["user"],
            state["is_lazer"],
            NGM[state["mode"]],
            state["mods"],
            low,
            high,
            0,
            state["query"],
            state["source"],
        )
    except NetworkError as e:
        mods = f" mod:{state['mods']}" if state["mods"] else ""
        await UniMessage.text(
            f"在查找用户：{state['username']} {NGM[state['mode']]}模式 第一名成绩{state['range']}{mods} 时 {str(e)}"
        ).finish(reply_to=True)
    await UniMessage.image(raw=data).finish(reply_to=True)
