import shlex
from pathlib import Path

from nonebot.rule import ArgumentParser, parser_message
from nonebot.internal.adapter import Event
from nonebot_plugin_alconna import Text, UniMessage
from nonebot.exception import ParserExit, ActionFailed

from .registration import CommandArgs, osu_command
from ..api import get_beatmapsets_info, osu_api
from ..mania import Options, convert_mania_map
from ..schema import Beatmap
from ..utils import extract_beatmap_id, extract_beatmapset_id
from .map_context import resolve_map_context, resolve_map_id, get_last_set_id, remember_map, remember_set

parser = ArgumentParser("convert", allow_abbrev=False, description="变换mania谱面")
parser.add_argument("--set", type=int, help="要转换的谱面的setid")
parser.add_argument("--map", type=int, help="要转换的谱面的mapid")
parser.add_argument("--fln", action="store_true", help="将谱面转换为反键")
parser.add_argument("--rate", type=float, help="谱面倍速速率")
parser.add_argument("--end_rate", type=float, help="谱面倍速速率的最大值")
parser.add_argument("--step", type=float, help="谱面倍速的step")
parser.add_argument("--od", type=float, help="改变谱面od到指定值")
parser.add_argument("--nsv", action="store_true", help="移除谱面所有sv")
parser.add_argument("--nln", action="store_true", help="移除谱面所有ln")
parser.add_argument("--gap", nargs="?", default="150", type=float, help="指定反键的间距时间，默认150ms")
parser.add_argument("--thres", nargs="?", default="100", type=float, help="指定转反键时ln转换为note的阈值，默认100ms")

convert = osu_command("convert", aliases={"cv"}, priority=13)


@convert.handle()
async def _convert(event: Event, arg: CommandArgs):
    if any(not isinstance(segment, Text) for segment in arg):
        await UniMessage.text("转换参数必须是文本").finish(reply_to=True)
    token = parser_message.set("")
    try:
        args = parser.parse_args(shlex.split(arg.extract_plain_text()))
    except ValueError as e:
        await UniMessage.text(str(e)).finish(reply_to=True)
    except ParserExit as e:
        if e.status == 0:
            await UniMessage.image(path=Path(__file__).parents[1] / "osufile" / "convert.jpg").finish(reply_to=True)
        await UniMessage.text(e.message or parser.format_usage()).finish(reply_to=True)
    finally:
        parser_message.reset(token)
    options = Options(**vars(args))
    explicit = options.map is not None or options.set is not None
    if not explicit:
        context = await resolve_map_context(event)
        if context.map_id:
            options.map = int(context.map_id)
        elif context.set_id:
            options.set = int(context.set_id)
    if options.map:
        map_data = await osu_api("map", map_id=options.map)
        mapinfo = Beatmap(**map_data)
        beatmapsets_info = await get_beatmapsets_info(mapinfo.beatmapset_id)
        options.set = mapinfo.beatmapset_id
        options.beatmapsets = beatmapsets_info
    if not options.set:
        await UniMessage.text("请提供需要转换的谱面setid").finish(reply_to=True)
    if options.rate and not options.map:
        await UniMessage.text("倍速转换需要具体难度，请提供 --map 或先用 /map 选择谱面").finish(reply_to=True)
    if options.nln and options.fln:
        await UniMessage.text("指令矛盾！").finish(reply_to=True)
    osz_file = await convert_mania_map(options)
    if not osz_file:
        await UniMessage.text("未找到该地图，请检查是否搞混了mapID与setID").finish(reply_to=True)
    if explicit:
        if options.map:
            remember_map(event, options.map, options.set)
        else:
            remember_set(event, options.set)
    file_path = osz_file.absolute()
    try:
        await UniMessage.file(path=file_path, name=osz_file.name).send()
    except ActionFailed:
        await UniMessage.text("上传文件失败，可能是群空间满或没有权限导致的").send(reply_to=True)
    finally:
        try:
            osz_file.unlink()
        except PermissionError:
            ...


change = osu_command("倍速")


@change.handle()
async def _(event: Event, msg: CommandArgs):
    args = msg.extract_plain_text().strip().split()
    argv = ["--map"]
    if not args:
        if await resolve_map_id(event):
            await UniMessage.text("请输入倍速速率，例如 /倍速 1.2").finish(reply_to=True)
        await UniMessage.text("请输入需要倍速的地图mapID").finish(reply_to=True)
    args[0] = extract_beatmap_id(args[0]) or args[0]
    implicit = len(args) == 1 and (not args[0].isdigit() or 1 <= int(args[0]) <= 10)
    if implicit and (last_map_id := await resolve_map_id(event)):
        args.insert(0, last_map_id)
    set_id = args[0]
    if not set_id.isdigit():
        await UniMessage.text("请输入正确的mapID").finish(reply_to=True)
    argv.append(set_id)
    if len(args) >= 2:
        argv.append("--rate")
        if "-" in args[1]:
            low, high = args[1].split("-")
            argv.extend([low, "--end_rate", high, "--step", "0.05"])
        else:
            argv.append(args[1])
    else:
        await UniMessage.text("请输入倍速速率").finish(reply_to=True)
    args = parser.parse_args(argv)
    options = Options(**vars(args))
    if options.map:
        map_data = await osu_api("map", map_id=options.map)
        mapinfo = Beatmap(**map_data)
        beatmapsets_info = await get_beatmapsets_info(mapinfo.beatmapset_id)
        options.set = mapinfo.beatmapset_id
        options.beatmapsets = beatmapsets_info
    osz_path = await convert_mania_map(options)
    if not osz_path:
        await UniMessage.text("未找到该地图，请检查是否搞混了mapID与setID").finish(reply_to=True)
    if not implicit:
        remember_map(event, options.map, options.set)
    try:
        await UniMessage.file(path=osz_path.absolute(), name=osz_path.name).send()
    except ActionFailed:
        await UniMessage.text("上传文件失败，可能是群空间满或没有权限导致的").send(reply_to=True)
    finally:
        try:
            osz_path.unlink()
        except PermissionError:
            ...


generate_full_ln = osu_command("反键")


@generate_full_ln.handle()
async def _(event: Event, msg: CommandArgs):
    args = msg.extract_plain_text().strip().split()
    explicit = bool(args)
    if not explicit:
        set_id = await get_last_set_id(event)
        if not set_id:
            await UniMessage.text("请输入需要转ln的地图setID，或先查询一张谱面").finish(reply_to=True)
        args = [set_id]
    raw_set_id = args[0]
    parsed_set_id = extract_beatmapset_id(raw_set_id)
    if not parsed_set_id and (linked_map_id := extract_beatmap_id(raw_set_id)):
        map_data = await osu_api("map", map_id=int(linked_map_id))
        parsed_set_id = str(map_data["beatmapset_id"])
    args[0] = parsed_set_id or raw_set_id
    set_id = args[0]
    if not set_id.isdigit():
        await UniMessage.text("请输入正确的setID").finish(reply_to=True)
    argv = ["--set", set_id, "--fln"]
    if len(args) >= 2:
        argv.append("--gap")
        argv.append(args[1])
    if len(args) >= 3:
        argv.append("--thres")
        argv.append(args[2])
    args = parser.parse_args(argv)
    options = Options(**vars(args))
    osz_path = await convert_mania_map(options)
    if not osz_path:
        await UniMessage.text("未找到该地图，请检查是否搞混了mapID与setID").finish(reply_to=True)
    if explicit:
        remember_set(event, set_id)
    try:
        await UniMessage.file(path=osz_path.absolute(), name=osz_path.name).send()
    except ActionFailed:
        await UniMessage.text("上传文件失败，可能是群空间满或没有权限导致的").send(reply_to=True)
    finally:
        try:
            osz_path.unlink()
        except PermissionError:
            ...
