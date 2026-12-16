from __future__ import annotations


HELP_TOPICS = {
    "overview": (
        "OSUBot 指令帮助\n"
        "先使用 /bind <用户名、UID或主页链接> 绑定账号，再用 /info、/bp、/bl、/rl 等指令查询。\n"
        "发送 /h 查看命令表，或发送 /h bs 查看对应的参数和示例。\n"
        "通用格式：/命令 [玩家] [序号或范围]:[模式] [+Mods] [&sb]\n"
        "字母或汉字开头的参数要留空格，如 /info peppy。数字和符号可以连写，如 /bp5、/bp+HD、/info：m。\n"
        "模式简称：o=osu!、t=taiko、c=catch、m=mania。\n"
        "可继续询问：绑定、模式、成绩、谱面、资料、多人、SB服，或“全部指令”。"
    ),
    "bind": (
        "账号绑定\n"
        "/bind <用户名、UID或主页链接>：绑定 osu! 账号\n"
        "/unbind：解除绑定。绑定和解绑也可简写为 /bi 和 /ub。\n"
        "示例：/bind peppy、/bind id:2、/bind https://osu.ppy.sh/users/2\n"
        "纯数字用户名会优先按用户名查找；需要明确使用 UID 时写 id:<UID>。"
    ),
    "mode": (
        "模式设置\n"
        "/mode：查看当前默认模式\n"
        "/mode <模式>：修改默认模式，例如 /mode m，也可写 /mo m 或 /sm m\n"
        "简称：o/0=osu!，t/1=taiko，c/2=catch，m/3=mania。\n"
        "临时指定模式可写 /info :m、/bl :c；未指定时使用绑定账号的默认模式。\n"
        "官网成绩查询默认包含 lazer 与 stable 成绩，无需切换；成绩图会逐条标注来源。"
    ),
    "score": (
        "成绩查询\n"
        "单条 / 列表：最佳 /b、/bs；最近游玩 /r、/rs；最近通过 /p、/ps；指定谱面 /s、/ss。\n"
        "/b #5 查第 5 条 BP，/r 3 查最近第 3 次游玩，/p #3 查最近第 3 次通过。\n"
        "/bs、/rs、/ps 不带参数时列出 20 条。/bs 5 取前 5 条，/rs #3-5 取第 3 至 5 条，"
        "/rs 5 +HD 取最近 5 条 HD 成绩。\n"
        "可用 uid=2 或 qq=12345678 指定玩家。/bs、/rs、/ps、/ss 只查到一条时会发单图。\n"
        "/t 7 查近 7 天新增的 BP，/t 2-7 排除最近 24 小时，/t 0 查近 999 天。\n"
        "/ba 分析 BP，/bf 查看理论 FC，/bf #2 查看第 2 页。\n"
        "/bp [序号]：单条最佳成绩，例如 /bp 5\n"
        "/bl [起始-结束]：BP 列表，默认 1-30，例如 /bl 31-60\n"
        "/first [序号或范围]：玩家的第一名成绩，默认 1-30，例如 /first 1-20\n"
        "/re [序号]、/rl [范围]：单条/列表最近游玩，包含未通过\n"
        "/pr [序号]、/pl [范围]：单条/列表最近通过成绩\n"
        "/sc [mapid]：指定谱面成绩；查询过谱面后可省略 mapid\n"
        "/sl [mapid] [范围]：该谱面各 Mod 组合的最佳成绩列表\n"
        "/nb [#天数]：最近新增 BP；/bpa：BP 分析；/hs [#天数]：PP/排名历史\n"
        "/fix [玩家]:[模式]：计算 BP 中小掉连成绩理论 FC 后的排名与总 PP；私服支持常规模式 0-3\n"
        "可附加玩家、模式和 Mods，例如 /bp peppy 5:o +HDHR。\n"
        "BP、最近游玩、最近通过、谱面成绩和榜一都可以先筛选再取序号或范围。\n"
        "/bs rank=A rank=S pp>=300 查 A 或 S 且至少 300 PP。/rs 98a+ #2-5 取命中的第 2 到 5 条。\n"
        "/s 取最高 PP，/ss 按时间倒序，默认 20 条，有条件时默认 100 条。/s #2 取第 2 条。\n"
        "/s scoreid=123456789 可直接查成绩，也可贴新版 /scores/编号 链接。/s b123 查谱面 123。\n"
        "可连写 /bs acc>=98,pp>200、/r rank=A#2、/p acc>95+HD、/r acc>95+4K、/r 98a+#2。\n"
        "文本用 = 查包含、== 查相同、!= 排除、~ 正则、~= 模糊搜索，含空格时加引号。\n"
        '例如 /bs title="Freedom Dive"、/ps length>3:30、/bs tag=anime、/rs rank>=A。\n'
        "r 星数、k 评级、m Mods、a 曲师、c 谱师、b 谱面 ID、s 谱面集 ID、d 难度名、v 客户端。\n"
        "acc 准确率、cb 连击、x 失误、q 彩黄比、sp 转盘数、speed 倍速、kw 关键词。\n"
        "还可查 host、guest、genre、language、source、alias、replay、total、mf、md、ml。\n"
        "快速写法有 300pp+、98a+、5-7*、7d、24h、fc、nofc、-DT、=HDHR。\n"
        "+HD 或 mod==HD 只查 HD，mod=HD 也含 HDHR。mod!=HD 排除 HD，+NM 查无玩法 Mod 的成绩。"
    ),
    "map": (
        "谱面工具\n"
        "/m [mapid] [+Mods]：单张难度信息\n"
        "/m [mapid] acc=98 miss=1 combo=800 rate=1.2：计算指定情景 PP（参数可省略）\n"
        "/m 123 98 500 2 按 98% 准确率、500 连击和 2 次失误估算 PP。\n"
        "/bm [setid]：谱面集信息。/m s123 看最高星难度，/audio s123 试听谱面集。\n"
        "/bg 123 456 可一次获取多张背景。\n"
        "/sc [mapid]：查询玩家在谱面上的成绩\n"
        "/bg（/gb）[mapid]：获取背景；/au（/a）[mapid]：试听谱面音频\n"
        "/预览 [mapid]:[模式]：生成普通预览图\n"
        "/预览 [mapid] +gif：生成约 10 秒的动态预览\n"
        "/完整预览 [mapid]：生成完整预览图片；/vp [mapid]：生成完整预览视频\n"
        "/dl [setid]：下载谱面集；/倍速、/反键：谱面转换\n"
        "支持 osu! 谱面链接。群友发 /pr 查到一条成绩后，其他人可直接发 /map 看对应谱面。\n"
        "群里最近的谱面保留 30 分钟。/bm、/s、/ss、/bg、/au、/预览、/dl、/反键 可省略 ID。\n"
        "/倍速 1.2、/cv --rate 1.2 和 /ra best 也可接着使用群里的谱面。\n"
        "非 std 谱面会自动使用原生模式，不能强制转成其他模式。完整视频渲染可能需要等待。"
    ),
    "profile": (
        "账号资料与设置\n"
        "/info [玩家]:[模式]：玩家资料，例如 /i peppy\n"
        "/i peppy 7 对比 7 天前的资料，官网默认对比前一天。\n"
        "/mu 查看已绑定玩家主页，/mu peppy, uid=3 查看多个主页。/update 刷新资料缓存。\n"
        "/f 默认列出 20 位好友，/f 1-100 最多列出 100 位。\n"
        "/rank：群内 PP 排名；/推荐、/j、/rec：个性化谱面推荐"
    ),
    "replay": (
        "回放分析（官网成绩或本地文件，别名 /replay、/ra）\n"
        "直接发送 .osr 文件即可分析，无需绑定；QQ 群文件和私聊文件均可。\n"
        "/ra 上传 [+png/+gif/+mp4]：准备上传，自制谱面先发匹配的 .osu，再发 .osr；可提供含音频的 .osz。\n"
        "/ra 本地 [+png/+gif/+mp4]：重新分析当前会话中自己最后上传的回放。\n"
        "临时文件保留 10 分钟；.osr 最大 64 MiB，.osu 16 MiB，.osz 128 MiB。匹配谱面按原始 MD5 校验。\n"
        "/回放分析 <成绩ID或新版成绩链接>：分析该成绩的回放，无需绑定\n"
        "/回放分析 [玩家]:[模式]：分析最近一次完成的成绩，省略玩家时使用绑定账号\n"
        "/回放分析 <玩家> <mapid>：分析该谱面最高分；也可写 user=<玩家或UID> bid=<mapid>\n"
        "添加 recent 查询最近成绩，+fail 包含未通过；best 需要指定谱面。\n"
        "默认 std 输出 GIF，其他模式输出全谱 PNG 判定概览；+png、+gif、+mp4 可指定格式。\n"
        "times=30 duration=10 截取从首个物件后 30 秒开始的 10 秒区间；+gif/+mp4 默认从 0 秒开始截取 10 秒。\n"
        "duration 最大 30 秒，GIF 最多 4 个采样起点（用 + 分隔），MP4 只接受一个。\n"
        "示例：/ra 6086051920；/ra peppy 4498112 +gif；/ra :m recent +fail +png。\n"
        "返回回放图像及重算的准确率、最大连击、判定摘要。模式和 Mods 从回放读取，目标成绩需有可访问的回放。"
    ),
    "game": (
        "多人和其他功能\n"
        "/mp 查上次的普通比赛历史，/rt 或 /mra 查群内最近一次比赛或房间的评分。\n"
        "/mra m123 查比赛，/mra r123 查房间。skip=1 跳过首局，ignore=1 忽略末局。\n"
        "remove=3,5 剔除第 3、5 局，e1.5 给 EZ 分数乘 1.5，:r 先去重，:f 只排除未通过成绩，保留同局其他人的分数。\n"
        "/md <成就名>：查询 medal 获得方式\n"
        "/ma [模式]：查看已获得成就；/ar [模式]：推荐未获得成就\n"
        "/音频猜歌、/图片猜歌、/谱面猜歌：开始猜歌游戏\n"
        "/GIF猜歌（或 /谱面猜歌 +GIF）：四模式动图猜歌，使用 /谱面提示 获取提示"
    ),
    "sb": (
        "ppysb 服务器查询\n"
        "/sbbind <玩家>：绑定 ppysb；/sbunbind：解除绑定\n"
        "/mode :[模式] &sb：查看或修改 ppysb 独立默认模式\n"
        "在普通查询末尾添加 &sb，例如 /info &sb、/bl :4 &sb、/rl :5 &sb、/sc <mapid>:6 &sb。\n"
        "模式 0/1/2/3：std/taiko/catch/mania；4/5/6：RX std/taiko/catch；8：AP std。\n"
        "/fix &sb 支持常规模式 0-3；RX/AP 使用私服专用 PP 算法，暂不支持理论 FC。"
    ),
    "g0v0": (
        "g0v0（咕哦服）服务器查询\n"
        "/gubind <玩家>：绑定 g0v0 账号；/guunbind：解除绑定\n"
        "在普通查询末尾添加 &gu 即可切换到 g0v0 服务器，例如 /info &gu、/bl :4 &gu、\n"
        "/rl :5 &gu、/sc <mapid>:6 &gu。\n"
        "模式 0/1/2/3：std/taiko/catch/mania；4/5/6/8：RX std/RX taiko/RX catch/AP std。\n"
        "其他成绩查询与分析指令（/bp、/bl、/re、/rl、/pr、/pl、/sc、/sl、/first、/bpa 等）\n"
        "均支持 &gu 后缀；g0v0 不支持 /hs。/fix &gu 支持常规模式 0-3，暂不支持 RX/AP。"
    ),
}

TOPIC_ALIASES = {
    "h": "overview",
    "bi": "bind",
    "ub": "bind",
    "mo": "mode",
    "sm": "mode",
    "i": "profile",
    "j": "profile",
    "rec": "profile",
    "a": "map",
    "gb": "map",
    "mra": "game",
    "b": "score",
    "bs": "score",
    "bests": "score",
    "bps": "score",
    "pass": "score",
    "passes": "score",
    "recents": "score",
    "scores": "score",
    "audio": "map",
    "song": "map",
    "friend": "profile",
    "friends": "profile",
    "f": "profile",
    "t": "score",
    "ba": "score",
    "bf": "score",
    "r": "score",
    "rs": "score",
    "p": "score",
    "ps": "score",
    "s": "score",
    "ss": "score",
    "help": "overview",
    "帮助": "overview",
    "概览": "overview",
    "绑定": "bind",
    "账号": "bind",
    "模式": "mode",
    "成绩": "score",
    "bp": "score",
    "bl": "score",
    "bplist": "score",
    "pfm": "score",
    "re": "score",
    "recent": "score",
    "最近": "score",
    "rl": "score",
    "pr": "score",
    "pl": "score",
    "score": "score",
    "sc": "score",
    "sl": "score",
    "scorelist": "score",
    "scorehistory": "score",
    "历史成绩": "score",
    "nb": "score",
    "tbp": "score",
    "bpa": "score",
    "bp分析": "score",
    "fix": "score",
    "bpfix": "score",
    "理论fc": "score",
    "first": "score",
    "firsts": "score",
    "fs": "score",
    "榜一": "score",
    "第一名": "score",
    "hs": "score",
    "history": "score",
    "谱面": "map",
    "地图": "map",
    "beatmap": "map",
    "m": "map",
    "bm": "map",
    "bmap": "map",
    "bg": "map",
    "getbg": "map",
    "dl": "map",
    "osudl": "map",
    "预览": "map",
    "preview": "map",
    "完整预览": "map",
    "视频预览": "map",
    "vp": "map",
    "回放": "replay",
    "回放分析": "replay",
    "replay": "replay",
    "ra": "replay",
    "资料": "profile",
    "设置": "profile",
    "用户": "profile",
    "info": "profile",
    "mu": "profile",
    "rank": "profile",
    "推荐": "profile",
    "多人": "game",
    "比赛": "game",
    "match": "game",
    "游戏": "game",
    "mp": "game",
    "rating": "game",
    "rt": "game",
    "medal": "game",
    "md": "game",
    "ppysb": "sb",
    "sb服": "sb",
    "sbbind": "sb",
    "sbunbind": "sb",
    "g0v0": "g0v0",
    "gu": "g0v0",
    "咕哦服": "g0v0",
    "gubind": "g0v0",
    "guunbind": "g0v0",
}

TOPIC_LABELS = "概览、绑定、模式、成绩、谱面、回放、资料、多人、SB服、g0v0、全部"


def get_command_help(topic: str | None = "overview") -> str:
    """Return exact manual command help for matchers and LLM tools."""
    normalized = (topic or "overview").strip().lower().lstrip("/")
    normalized = TOPIC_ALIASES.get(normalized, normalized)
    if normalized in {"all", "全部", "完整", "所有指令"}:
        return "\n\n".join(HELP_TOPICS[name] for name in HELP_TOPICS if name != "overview")
    if normalized in HELP_TOPICS:
        return HELP_TOPICS[normalized]
    return f"没有找到该帮助主题。可用主题：{TOPIC_LABELS}。"
