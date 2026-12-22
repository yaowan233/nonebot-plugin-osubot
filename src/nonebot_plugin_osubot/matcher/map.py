from nonebot.typing import T_State
from nonebot.internal.adapter import Event
from nonebot_plugin_alconna import UniMessage

from .registration import osu_command
from .utils import split_msg
from .map_context import resolve_map_id, get_last_set_id, remember_map, remember_set
from ..exceptions import NetworkError
from ..beatmap_validation import SuspiciousBeatmapError
from ..draw import draw_map_info, draw_bmap_info
from ..performance import PerformanceScenarioError, parse_performance_scenario

osu_map = osu_command("map", aliases={"m", "beatmap"})
bmap = osu_command("bmap", aliases={"bm"})


@osu_map.handle(parameterless=[split_msg()])
async def _map(event: Event, state: T_State):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    explicit_map_id = state["target"]
    map_id = explicit_map_id or await resolve_map_id(event)
    mods = state["mods"]
    if not map_id:
        await UniMessage.text("请输入地图ID，或先查询一张谱面").finish(reply_to=True)
    try:
        scenario = parse_performance_scenario(state["query"])
        if state["mode_explicit"] and scenario is not None:
            m = await draw_map_info(map_id, mods, int(state["mode"]), scenario=scenario)
        elif state["mode_explicit"]:
            m = await draw_map_info(map_id, mods, int(state["mode"]))
        elif scenario is not None:
            m = await draw_map_info(map_id, mods, scenario=scenario)
        else:
            m = await draw_map_info(map_id, mods)
    except (NetworkError, PerformanceScenarioError, SuspiciousBeatmapError) as e:
        mods = f" mod:{state['mods']}" if state["mods"] else ""
        await UniMessage.text(f"在查找地图mapid:{map_id}{mods}时 {str(e)}").finish(reply_to=True)
    if explicit_map_id:
        remember_map(event, map_id, state.get("set_id"), request=state.get("score_map_request"))
    await UniMessage.image(raw=m).finish(reply_to=True)


@bmap.handle(parameterless=[split_msg()])
async def _bmap(event: Event, state: T_State):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    explicit_set_id = state["target"]
    set_id = explicit_set_id
    try:
        if not set_id:
            set_id = await get_last_set_id(event)
        if not set_id:
            await UniMessage.text("请输入setID，或先查询一张谱面").finish(reply_to=True)
        m = await draw_bmap_info(set_id)
    except NetworkError as e:
        mods = f" mod:{state['mods']}" if state["mods"] else ""
        await UniMessage.text(f"在查找地图setid:{set_id}{mods}时 {str(e)}").finish(reply_to=True)
    if bid := state.get("map_for_set"):
        remember_map(event, bid, set_id, request=state.get("score_map_request"))
    elif explicit_set_id:
        remember_set(event, set_id, request=state.get("score_map_request"))
    await UniMessage.image(raw=m).finish(reply_to=True)
