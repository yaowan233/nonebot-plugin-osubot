from pathlib import Path

from nonebot_plugin_alconna import UniMessage

from .registration import CommandArgs, osu_command
from ..help_data import HELP_TOPICS, TOPIC_ALIASES, TOPIC_LABELS, get_command_help

osu_help = osu_command("osuhelp", aliases={"h", "oh", "OSUBot", "osubot", "osu帮助"})

with open(Path(__file__).parent.parent / "osufile" / "detail.png", "rb") as f:
    img2 = f.read()
# /oh 默认直接展示完整命令表；保留 img1 名称兼容既有导入与测试。
img1 = img2


@osu_help.handle()
async def _help(arg: CommandArgs):
    arg = arg.extract_plain_text().strip().lower().lstrip("/")
    if arg in {"detail", "详细", "详情"}:
        await UniMessage.image(raw=img2).finish(reply_to=True)
    if arg in {"", "overview", "概览"}:
        await UniMessage.image(raw=img1).finish(reply_to=True)
    topic = TOPIC_ALIASES.get(arg, arg)
    if topic in HELP_TOPICS:
        await UniMessage.text(get_command_help(topic)).finish(reply_to=True)
    await UniMessage.text(f"没有找到该帮助主题。可用主题：{TOPIC_LABELS}\n发送 /oh 查看完整命令表。").finish(
        reply_to=True
    )
