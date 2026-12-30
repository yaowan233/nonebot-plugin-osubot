import re
import math
from contextlib import nullcontext
from dataclasses import dataclass

from nonebot.exception import ActionFailed
from httpx import HTTPError
from nonebot.internal.adapter import Bot, Event
from nonebot_plugin_orm import get_session
from nonebot_plugin_alconna import UniMessage

from .registration import CommandArgs, osu_command
from .map_context import resolve_map_id, score_map_query
from ..api import get_server
from ..utils import parse_score_link
from ..bindings import find_binding
from ..draw.replay import render_replay_with_core
from ..draw.core_preview import CorePreviewError
from ..replay_uploads import (
    UPLOAD_LIMITS,
    get_replay_upload,
    replay_attachments,
    claim_replay_attachments,
    analyse_replay_upload,
    store_replay_attachments,
)
from .replay_upload import replay_result_message, upload_options

replay_analysis = osu_command("回放分析", aliases={"回放", "replay", "ra"})


@dataclass(slots=True)
class ReplayQuery:
    score_id: str | None = None
    user: str | None = None
    bid: str | None = None
    mode: str | None = None
    fmt: str | None = None
    times: str | None = None
    duration: float | None = None
    score_select: str | None = None
    include_fails: bool = False

    @property
    def needs_map(self) -> bool:
        return self.score_select == "best" and self.bid is None and self.score_id is None


def parse_replay_query(text: str, *, default_bid: str | None = None) -> ReplayQuery:
    """A lone ID is a score; a player plus map ID selects that map's best."""
    query = _parse_replay_args(text)
    if query.needs_map:
        query.bid = default_bid
    return validate_replay_query(query)


def _parse_replay_args(text: str) -> ReplayQuery:
    query = ReplayQuery()
    text = text.strip().replace("：", ":").replace("＝", "=")
    values: dict[str, str] = {}

    def option(match: re.Match) -> str:
        key, value = match[1].lower(), match[2]
        if key in values:
            raise ValueError(f"参数 {key} 不能重复")
        values[key] = value
        return " "

    text = re.sub(r"(?<!\S)(user|bid|mode|times|duration)=([^\s]+)", option, text, flags=re.I)
    formats = re.findall(r"(?<!\S)\+(png|gif|mp4)(?!\S)", text, flags=re.I)
    if len(formats) > 1:
        raise ValueError("只能选择一种输出格式：+png、+gif 或 +mp4")
    query.fmt = formats[0].lower() if formats else None
    text = re.sub(r"(?<!\S)\+(?:png|gif|mp4)(?!\S)", " ", text, flags=re.I)
    selections = re.findall(r"(?<!\S)(best|recent)(?!\S)", text, flags=re.I)
    if len(selections) > 1:
        raise ValueError("只能选择 best 或 recent")
    query.score_select = selections[0].lower() if selections else None
    text = re.sub(r"(?<!\S)(?:best|recent)(?!\S)", " ", text, flags=re.I)
    query.include_fails = bool(re.search(r"(?<!\S)\+fail(?!\S)", text, flags=re.I))
    text = re.sub(r"(?<!\S)\+fail(?!\S)", " ", text, flags=re.I).strip()
    # Mode suffixes follow the other bot commands, e.g. peppy:m.
    suffix = re.search(r":([\w!]+)\s*$", text)
    if suffix:
        if "mode" in values:
            raise ValueError("模式不能重复指定")
        values["mode"] = suffix[1]
        text = text[: suffix.start()].strip()
    if "mode" in values:
        query.mode = get_server("osu").parse_mode(values["mode"]).key
    query.user = values.get("user")
    query.bid = values.get("bid")
    if score_id := parse_score_link(text):
        query.score_id = score_id
    elif text.isdecimal() and query.user is None and query.bid is None:
        query.score_id = text
    elif text:
        player_map = re.fullmatch(r"(.+?)\s+(\d+)", text)
        if player_map:
            if query.user is not None or query.bid is not None:
                raise ValueError("玩家或谱面 ID 不能重复指定")
            query.user, query.bid = player_map[1].strip(), player_map[2]
        elif query.user is None:
            query.user = text
        else:
            raise ValueError("无法识别的回放参数")
    query.times = values.get("times")
    if "duration" in values:
        try:
            query.duration = float(values["duration"])
        except ValueError as error:
            raise ValueError("duration 应为 0 到 30 之间的秒数") from error
    return query


def validate_replay_query(query: ReplayQuery) -> ReplayQuery:
    """Apply the same replay options and limits to commands and agent tools."""
    if query.bid is not None and (not query.bid.isdecimal() or int(query.bid) <= 0):
        raise ValueError("bid 应为正整数谱面 ID")
    if query.score_id is not None:
        if not query.score_id.isdecimal() or int(query.score_id) <= 0:
            raise ValueError("成绩 ID 应为正整数")
        if query.user is not None or query.bid is not None or query.mode or query.score_select or query.include_fails:
            raise ValueError("成绩 ID 查询不能同时指定玩家、谱面、模式、best/recent 或 +fail")
    if query.score_select == "best" and query.bid is None:
        raise ValueError("best 查询需要提供 bid=<谱面ID>")
    selection = query.score_select or ("best" if query.bid else "recent")
    if query.include_fails and selection != "recent":
        raise ValueError("+fail 仅适用于 recent 查询")
    if query.times is not None:
        points = query.times.split("+")
        if len(points) > 4 or (query.fmt == "mp4" and len(points) != 1):
            raise ValueError("最多支持 4 个采样起点，MP4 只能指定一个")
        for point in points:
            if point == "preview":
                continue
            try:
                seconds = float(point)
            except ValueError as error:
                raise ValueError("times 应为非负秒数或 preview，多个起点用 + 分隔") from error
            if not math.isfinite(seconds) or seconds < 0:
                raise ValueError("times 应为非负秒数或 preview")
    if query.duration is not None:
        if not math.isfinite(query.duration) or not 0 < query.duration <= 30:
            raise ValueError("duration 应大于 0 且不超过 30 秒")
    if query.fmt in {"gif", "mp4"}:
        query.duration = query.duration or 10
        query.times = query.times or "0"
    elif (query.times is None) != (query.duration is None):
        raise ValueError("截取回放区间需同时提供 times=<起点秒数> 和 duration=<时长秒数>")
    return query


@replay_analysis.handle()
async def _replay_upload_command(bot: Bot, event: Event, arg: CommandArgs):
    text = arg.extract_plain_text().strip()
    local = re.match(r"^(上传|本地|文件)(?:\s+|$)", text)
    files = [item for item in await replay_attachments(bot, event) if item.suffix in UPLOAD_LIMITS]
    if not local and not files:
        return
    if files:
        files = claim_replay_attachments(bot, event, files)
        if not files:
            await replay_analysis.finish()
    try:
        query = parse_replay_query(text[local.end() :] if local else text)
        options = upload_options(query)
        session = get_replay_upload(bot, event, create=True)
        async with session.processing_lock:
            await _handle_local_replay(bot, event, files, local, options)
    except (ValueError, CorePreviewError, HTTPError, ActionFailed, OSError) as error:
        await UniMessage.text(f"{error}\n发送 /oh 回放 查看上传用法。").finish(reply_to=True)


async def _handle_local_replay(bot, event, files, local, options):
    if files:
        await store_replay_attachments(bot, event, files, options)
        if not any(item.suffix == ".osr" for item in files):
            await UniMessage.text("已暂存谱面资源，请继续发送 .osr 回放文件。").finish(reply_to=True)
    elif local and local[1] == "上传":
        session = get_replay_upload(bot, event, create=True)
        session.options = options
        await UniMessage.text(
            "请在 10 分钟内发送 .osr；自制谱面请先发送匹配的 .osu，视频可先发送含音频的 .osz。"
            "也可直接发送 .osr 开始默认分析。"
        ).finish(reply_to=True)
    await UniMessage.text("正在分析上传的回放，请稍候…").send(reply_to=True)
    with score_map_query(event) as request:
        preview = await analyse_replay_upload(bot, event, options)
        message = replay_result_message(preview, event, request=request)
    await message.finish(reply_to=True)


@replay_analysis.handle()
async def _replay(event: Event, arg: CommandArgs):
    try:
        query = _parse_replay_args(arg.extract_plain_text())
        implicit = query.needs_map
        if implicit:
            query.bid = await resolve_map_id(event)
        validate_replay_query(query)
        with nullcontext() if implicit else score_map_query(event) as request:
            if request and query.bid:
                request.select(query.bid)
            if query.score_id is None and query.user is None:
                binding = await find_binding("osu", str(event.get_user_id()), session_factory=get_session)
                if binding is None:
                    await UniMessage.text(
                        "请提供成绩 ID、玩家名，或先用 /bind 绑定账号。发送 /oh 回放 查看用法。"
                    ).finish(reply_to=True)
                query.user = str(binding.osu_id)
                if query.mode is None:
                    query.mode = get_server("osu").parse_mode(str(binding.osu_mode)).key
            preview = await render_replay_with_core(
                score_id=query.score_id,
                user=query.user,
                bid=query.bid,
                mode=query.mode,
                score_select=query.score_select,
                include_fails=query.include_fails,
                fmt=query.fmt,
                times=query.times,
                duration=query.duration,
            )
            message = replay_result_message(preview, event, query.bid, remember=not implicit, request=request)
    except (ValueError, CorePreviewError) as error:
        await UniMessage.text(f"{error}\n发送 /oh 回放 查看用法。目标成绩需有可访问的回放。").finish(reply_to=True)
    await message.finish(reply_to=True)
