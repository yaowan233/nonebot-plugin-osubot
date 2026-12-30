from nonebot.typing import T_State
from nonebot.internal.adapter import Event
from nonebot_plugin_alconna import UniMessage

from .registration import osu_command
from .utils import split_msg
from .map_context import resolve_map_context, remember_map, remember_set
from ..api import get_beatmapset_preview_audio, get_preview_audio, osu_api
from ..exceptions import NetworkError

audio_preview = osu_command("au", aliases={"a", "audio", "song"})


async def _bid_to_sid(bid: int) -> int | None:
    """将谱面 ID(bid) 转换为谱面集 ID(sid)，失败返回 None。"""
    try:
        data = await osu_api("map", map_id=bid)
    except NetworkError:
        return None
    sid = data.get("beatmapset_id")
    return int(sid) if sid else None


async def _fetch_voice(raw_id: int) -> tuple[bytes | None, int | None]:
    """
    优先将 raw_id 视为 bid，按具体谱面拉取音频；
    若该 bid 的音频不可用，则退回到其谱面集默认音频；
    仅在它不是有效 bid 时，才直接将其视为 sid 拉取谱面集默认音频。
    """
    sid = await _bid_to_sid(raw_id)
    if sid is not None:
        voice = await get_preview_audio(raw_id)
        return voice or await get_beatmapset_preview_audio(sid), sid
    return await get_beatmapset_preview_audio(raw_id), None


@audio_preview.handle(parameterless=[split_msg()])
async def _audio(event: Event, state: T_State):
    if "error" in state:
        await UniMessage.text(state["error"]).finish(reply_to=True)
    raw = state.get("target")
    try:
        explicit_id = int(raw) if raw else None
    except (TypeError, ValueError):
        await UniMessage.text("无效的地图ID，请输入数字ID").finish(reply_to=True)
        return

    voice: bytes | None = None
    request = state.get("score_map_request")
    try:
        if state.get("set_id") and explicit_id is None:
            voice = await get_beatmapset_preview_audio(int(state["set_id"]))
            if voice:
                remember_set(event, state["set_id"], request=request)
        elif explicit_id is not None:
            voice, sid = await _fetch_voice(explicit_id)
            if voice:
                if sid is None:
                    remember_set(event, explicit_id, request=request)
                else:
                    remember_map(event, explicit_id, sid, request=request)
        else:
            # 未带 ID 时复用上下文：优先上一次 map 的 bid，其次上一次 bmap 的 sid
            context = await resolve_map_context(event)
            if context.map_id:
                voice = await get_preview_audio(int(context.map_id))
            if not voice and (last_set := await context.resolve_set_id()):
                voice = await get_beatmapset_preview_audio(int(last_set))
    except NetworkError as e:
        await UniMessage.text(f"谱面试听失败：{str(e)}").finish(reply_to=True)
        return

    if not voice:
        await UniMessage.text("无法获取该谱面的音频，请检查ID是否正确，或先查询一张谱面后再试听").finish(reply_to=True)
        return

    await UniMessage.voice(raw=voice).finish()
