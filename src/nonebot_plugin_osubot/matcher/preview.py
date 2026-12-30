import math

from nonebot.typing import T_State
from nonebot.internal.adapter import Event
from nonebot_plugin_alconna import UniMessage

from .registration import osu_command
from ..api import osu_api
from .utils import split_msg
from ..exceptions import NetworkError
from ..utils import NGM, normalize_map_mode
from .map_context import resolve_map_id, remember_map
from ..draw.osu_preview import render_preview, draw_osu_preview, draw_full_osu_preview

video_preview_commands = {"视频预览", "完整视频", "vpreview", "vp"}
generate_preview = osu_command(
    "预览",
    aliases={"preview", "完整预览", *video_preview_commands},
)


def is_gif_preview(state: T_State) -> bool:
    return "GIF" in "".join(mod.upper() for mod in state["mods"])


def format_estimated_time(seconds: float) -> str:
    rounded_seconds = max(10, math.ceil(seconds / 10) * 10)
    minutes, remaining_seconds = divmod(rounded_seconds, 60)
    if not minutes:
        return f"{remaining_seconds}秒"
    if not remaining_seconds:
        return f"{minutes}分钟"
    return f"{minutes}分{remaining_seconds}秒"


@generate_preview.handle(parameterless=[split_msg()])
async def _(event: Event, state: T_State):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    osu_id = state["target"] or await resolve_map_id(event)
    if not osu_id or not osu_id.isdigit():
        await UniMessage.text("请输入正确的地图mapID，或先查询一张谱面").finish(reply_to=True)
    try:
        data = await osu_api("map", map_id=int(osu_id))
    except NetworkError as e:
        await UniMessage.text(f"查找map_id:{osu_id} 信息时 {str(e)}").finish(reply_to=True)
    if not (0 <= int(state["mode"]) <= 3):
        await UniMessage.text("模式应为0-3！\n0: std\n1:taiko\n2:ctb\n3: mania").finish()
    if state["target"]:
        remember_map(event, osu_id, data["beatmapset_id"], request=state.get("score_map_request"))
    state["mode"] = normalize_map_mode(state["mode"], int(data["mode_int"]))

    command = state["command_name"]
    is_video_command = command in video_preview_commands
    want_gif = is_gif_preview(state)
    is_full_video = is_video_command or (command == "完整预览" and want_gif)
    mode_int = int(state["mode"])
    source_mode = int(data["mode_int"])

    # ------------------------------------------------------------------
    # 完整视频：视频命令，或带 +GIF 的完整预览。
    # ------------------------------------------------------------------
    if is_full_video:

        async def send_estimate(seconds: float) -> None:
            if seconds < 15:
                return
            estimate = format_estimated_time(seconds)
            await UniMessage.text(f"正在生成完整预览，预计还需约{estimate}，请稍候…").send(reply_to=True)

        video = await draw_full_osu_preview(
            int(osu_id),
            data["beatmapset_id"],
            progress_callback=send_estimate,
            target_mode=mode_int,
            mods=state["mods"],
            source_mode=source_mode,
            total_length=data.get("total_length"),
        )
        msg = UniMessage.video(raw=video.read_bytes(), name=video.name)
        if state["mode"] == "0":
            msg += UniMessage.text(
                f"点击预览：\nhttps://beatmap.try-z.net/?b={osu_id}\nhttps://beatmap.try-z.net/dev/?b={osu_id}"
            )
        await msg.finish(reply_to=False)

    # ------------------------------------------------------------------
    # GIF 预览（+GIF，非完整）：任意模式均通过 PyO3 原生渲染器输出 GIF。
    # ------------------------------------------------------------------
    if want_gif:
        pic = await draw_osu_preview(
            int(osu_id),
            data["beatmapset_id"],
            False,
            target_mode=mode_int,
            mods=state["mods"],
            source_mode=source_mode,
        )
        msg = UniMessage.image(raw=pic)
        if state["mode"] == "0":
            msg += UniMessage.text(
                f"点击预览：\nhttps://beatmap.try-z.net/?b={osu_id}\nhttps://beatmap.try-z.net/dev/?b={osu_id}"
            )
        await msg.finish(reply_to=True)

    # ------------------------------------------------------------------
    # 静态预览：std -> gif（保持旧 UX）；taiko/ctb/mania -> png
    # ------------------------------------------------------------------
    if state["mode"] == "0":
        pic = await render_preview(
            int(osu_id),
            data["beatmapset_id"],
            0,
            fmt="gif",
            mods=state["mods"],
            source_mode=source_mode,
        )
        msg = UniMessage.image(raw=pic) + UniMessage.text(
            f"点击预览：\nhttps://beatmap.try-z.net/?b={osu_id}\nhttps://beatmap.try-z.net/dev/?b={osu_id}"
        )
        await msg.finish(reply_to=True)
    elif state["mode"] in ("1", "2", "3"):
        pic = await render_preview(
            int(osu_id),
            data["beatmapset_id"],
            mode_int,
            fmt="png",
            mods=state["mods"],
            source_mode=source_mode,
            full_image=command == "完整预览",
        )
        await UniMessage.image(raw=pic).finish(reply_to=True)
    else:
        await UniMessage.text(f"{NGM[state['mode']]}模式暂不支持预览").finish()
