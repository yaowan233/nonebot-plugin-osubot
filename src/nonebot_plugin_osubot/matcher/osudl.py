from nonebot.internal.adapter import Event
from nonebot_plugin_alconna import UniMessage

from .registration import CommandArgs, osu_command
from .map_context import set_selection
from ..file import download_map

osudl = osu_command("osudl", aliases={"dl"})


@osudl.handle()
async def _osudl(event: Event, setid: CommandArgs):
    raw_set_id = setid.extract_plain_text().strip()
    async with set_selection(event, raw_set_id) as set_id:
        if not set_id or not set_id.isdigit():
            await UniMessage.text("请输入正确的setID，或先查询一张谱面").finish(reply_to=True)
        osz_path = await download_map(int(set_id))
    try:
        await UniMessage.file(path=osz_path.absolute(), name=osz_path.name).send()
    except Exception:
        await UniMessage.text("上传文件失败，可能是群空间满或没有权限导致的").send(reply_to=True)
    finally:
        try:
            osz_path.unlink()
        except PermissionError:
            ...
