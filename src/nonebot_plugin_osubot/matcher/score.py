from nonebot.params import Depends
from nonebot.typing import T_State
from nonebot.internal.adapter import Event
from nonebot_plugin_alconna import UniMessage

from .registration import osu_command
from ..utils import NGM
from .utils import split_msg
from .map_context import resolve_map_id, remember_map, track_explicit_map
from ..draw import get_score_data, draw_score_history
from ..exceptions import NetworkError
from ..draw.score import draw_score_by_id
from ..beatmap_validation import SuspiciousBeatmapError

score = osu_command("score", aliases={"s", "sc"})
score_history = osu_command(
    "scorelist",
    aliases={"ss", "scores", "sl", "scorehistory", "历史成绩"},
)


async def _by_id(event: Event, state: T_State):
    score_id = state["score_id"]
    request = state.get("score_map_request")
    try:
        data, bid, sid = await draw_score_by_id(score_id, on_map_selected=request.select if request else None)
    except (NetworkError, SuspiciousBeatmapError) as exc:
        await UniMessage.text(f"查询成绩 {score_id} 时 {exc}").finish(reply_to=True)
    remember_map(event, bid, sid, request=request)
    await UniMessage.image(raw=data).finish(reply_to=True)


@score.handle(parameterless=[split_msg(), Depends(track_explicit_map)])
async def _score(event: Event, state: T_State):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    if state.get("score_id"):
        return await _by_id(event, state)
    if state["range"]:
        await _score_history(event, state)
        return
    explicit_map_id = state["target"]
    map_id = explicit_map_id or await resolve_map_id(event)
    if not map_id:
        await UniMessage.text("请输入谱面ID，或先查询一张谱面").finish(reply_to=True)
    try:
        data = await get_score_data(
            state["user"],
            state["is_lazer"],
            NGM[state["mode"]],
            state["mods"],
            map_id,
            state["source"],
            search_condition=state["query"],
            index=state.get("score_index"),
            prefer_pp=state["command_name"] == "s",
        )
    except (NetworkError, SuspiciousBeatmapError) as e:
        mods = f" mod:{state['mods']}" if state["mods"] else ""
        await UniMessage.text(f"在查找用户：{state['username']} {NGM[state['mode']]}模式{mods} 成绩时 {str(e)}").finish(
            reply_to=True
        )
    if explicit_map_id:
        remember_map(event, map_id, state.get("set_id"), request=state.get("score_map_request"))
    await UniMessage.image(raw=data).finish(reply_to=True)


@score_history.handle(parameterless=[split_msg(), Depends(track_explicit_map)])
async def _score_history(event: Event, state: T_State):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    if state.get("score_id"):
        return await _by_id(event, state)
    explicit_map_id = state["target"]
    map_id = explicit_map_id or await resolve_map_id(event)
    if not map_id:
        await UniMessage.text("请输入谱面ID，或先查询一张谱面").finish(reply_to=True)
    try:
        short = state["command_name"] in {"ss", "s"}
        if short and not state["range"]:
            state["range"] = "1-100" if state["mods"] or state["query"] else "1-20"
        data = await draw_score_history(
            state["user"],
            state["is_lazer"],
            NGM[state["mode"]],
            state["mods"],
            map_id,
            state["source"],
            state["range"],
            single_if_unique=short,
            search_condition=state["query"],
        )
    except (NetworkError, SuspiciousBeatmapError) as e:
        mods = f" mod:{state['mods']}" if state["mods"] else ""
        await UniMessage.text(
            f"在查找用户：{state['username']} {NGM[state['mode']]}模式{mods} 谱面成绩列表时 {str(e)}"
        ).finish(reply_to=True)
    if explicit_map_id:
        remember_map(event, map_id, state.get("set_id"), request=state.get("score_map_request"))
    await UniMessage.image(raw=data).finish(reply_to=True)
