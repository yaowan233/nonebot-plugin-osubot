from nonebot.params import Depends, T_State
from nonebot.internal.adapter import Event
from nonebot_plugin_alconna import UniMessage

from .registration import osu_command
from ..utils import NGM
from ..mods import get_mods_list
from .utils import split_msg
from ..draw import draw_score
from ..draw.bp import draw_pfm, filter_bp_scores
from ..api import get_user_scores
from ..exceptions import NetworkError
from ..beatmap_validation import SuspiciousBeatmapError
from ..draw.score import cal_score_info, draw_selected_score
from .map_context import remember_map, track_score_map

recent = osu_command("recent", aliases={"r", "re", "RE", "Re", "rE"})
pr = osu_command("pr", aliases={"p", "pass", "PR", "Pr", "pR"})
recent_list = osu_command("rl", aliases={"rs", "recents", "relist", "recentlist"})
pass_list = osu_command("pl", aliases={"ps", "passes", "prlist", "passlist"})


async def _draw_recent_list(state: T_State, include_fails: bool, project: str, event: Event | None = None):
    mode = NGM[state["mode"]]
    filtered = bool(state["mods"] or state["query"])
    maximum = 100 if state["command_name"] in {"r", "p", "rs", "ps"} else 200
    if not state["range"]:
        state["range"] = f"1-{maximum if filtered else 30}"
    low, high = map(int, state["range"].split("-"))
    if not 0 < low <= high <= maximum:
        await UniMessage.text(f"仅支持查询最近1-{maximum}条成绩").finish(reply_to=True)
    try:
        scores = await get_user_scores(
            state["user"],
            mode,
            "recent",
            state["source"],
            not state["is_lazer"],
            include_fails,
            0 if filtered else low - 1,
            maximum if filtered else high - low + 1,
        )
        if state["mods"]:
            scores = [scores[i] for i in get_mods_list(scores, state["mods"], exact=True)]
        for score in scores:
            cal_score_info(state["is_lazer"], score, state["source"])
        if state["query"]:
            scores = await filter_bp_scores(scores, state["query"], state["source"])
        if filtered:
            scores = scores[low - 1 : high]
        if not scores:
            raise NetworkError("未查询到游玩记录")
        request = state.get("score_map_request")
        if event is not None and len(scores) == 1:
            if request:
                request.select(scores[0].beatmap.id, scores[0].beatmap.set_id)
            image, score = await draw_selected_score(scores[0], state["user"], state["is_lazer"], mode, state["source"])
            remember_map(event, score.beatmap.id, score.beatmap.set_id, request=request)
            return image
        if request:
            request.select(None)
        return await draw_pfm(project, state["user"], scores, scores, mode, source=state["source"], low_bound=low)
    except (NetworkError, SuspiciousBeatmapError) as e:
        mods = f" mod:{state['mods']}" if state["mods"] else ""
        await UniMessage.text(
            f"在查找用户：{state['username']} {mode}模式{mods} 最近{state['range']}成绩时 {str(e)}"
        ).finish(reply_to=True)


@recent_list.handle(parameterless=[Depends(track_score_map), split_msg()])
async def _recent_list(event: Event, state: T_State):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    pic = await _draw_recent_list(
        state, include_fails=True, project="relist", event=event if state["command_name"] == "rs" else None
    )
    await UniMessage.image(raw=pic).finish(reply_to=True)


@pass_list.handle(parameterless=[Depends(track_score_map), split_msg()])
async def _pass_list(event: Event, state: T_State):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    pic = await _draw_recent_list(
        state, include_fails=False, project="prlist", event=event if state["command_name"] == "ps" else None
    )
    await UniMessage.image(raw=pic).finish(reply_to=True)


async def _recent_score(event: Event, state: T_State, *, include_fails: bool):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    mode = NGM[state["mode"]]
    implicit_search = state["command_name"] in {"r", "p"} and not state["target"] and (state["query"] or state["mods"])
    if state["range"] or implicit_search:
        pic = await _draw_recent_list(state, include_fails, "relist" if include_fails else "prlist", event)
        await UniMessage.image(raw=pic).finish(reply_to=True)
    index = int(state["target"] or 1)
    maximum = 100 if state["command_name"] in {"r", "p"} else 200
    if not 1 <= index <= maximum:
        await UniMessage.text(f"仅支持查询最近1-{maximum}条成绩").finish(reply_to=True)
    request = state.get("score_map_request")
    try:
        data, map_id, set_id = await draw_score(
            "recent" if include_fails else "pr",
            state["user"],
            state["is_lazer"],
            mode,
            state["mods"],
            state["query"],
            state["source"],
            index,
            return_context=True,
            on_map_selected=request.select if request else None,
        )
    except (NetworkError, SuspiciousBeatmapError) as e:
        mods = f" mod:{state['mods']}" if state["mods"] else ""
        await UniMessage.text(
            f"在查找用户：{state['username']} {mode}模式{mods} 最近第{index}个成绩时 {str(e)}"
        ).finish(reply_to=True)
    remember_map(event, map_id, set_id, request=request)
    await UniMessage.image(raw=data).finish(reply_to=True)


@recent.handle(parameterless=[Depends(track_score_map), split_msg()])
async def _recent(event: Event, state: T_State):
    await _recent_score(event, state, include_fails=True)


@pr.handle(parameterless=[Depends(track_score_map), split_msg()])
async def _pr(event: Event, state: T_State):
    await _recent_score(event, state, include_fails=False)
