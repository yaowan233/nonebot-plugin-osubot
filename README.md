<div align="center">
  <a href="https://v2.nonebot.dev/store"><img src="https://github.com/A-kirami/nonebot-plugin-template/blob/resources/nbp_logo.png" width="180" height="180" alt="NoneBotPluginLogo"></a>
  <br>
  <p><img src="https://github.com/A-kirami/nonebot-plugin-template/blob/resources/NoneBotPlugin.svg" width="240" alt="NoneBotPluginText"></p>
</div>

<div align="center">

# nonebot-plugin-osubot

_✨ 面向 NoneBot2 的 osu! 查询与谱面工具插件 ✨_


<a href="./License">
    <img src="https://img.shields.io/github/license/yaowan233/nonebot-plugin-osubot.svg" alt="license">
</a>
<a href="https://pypi.python.org/pypi/nonebot-plugin-osubot">
    <img src="https://img.shields.io/pypi/v/nonebot-plugin-osubot.svg" alt="pypi">
</a>
<a href="https://codecov.io/gh/yaowan233/nonebot-plugin-osubot">
    <img src="https://codecov.io/gh/yaowan233/nonebot-plugin-osubot/branch/master/graph/badge.svg" alt="codecov">
</a>
<img src="https://img.shields.io/badge/python-3.11--3.15-blue.svg" alt="Python 3.11–3.15">

</div>


## 📖 介绍

nonebot-plugin-osubot 提供 osu! 四种模式的玩家资料、成绩、BP 分析、群内排名、多人比赛分析、谱面信息与谱面预览等功能。查询结果以适合聊天场景的图片呈现，并通过 `nonebot-plugin-uninfo` 获取跨适配器的用户、群组与频道信息。

项目修改自 [osuv2](https://github.com/Yuri-YuzuChaN/osuv2)，并针对 NoneBot2 的命令交互、绘图和多平台使用进行了持续维护。

> [!NOTE]
> 本部署额外内置 **g0v0（咕哦服）** 服务器查询支持：查询末尾加 `&gu` 即可切换到
> g0v0 服务器（osu!(lazer) 兼容服务器，含 RX/AP 模式），与官方 osu! API 和
> ppysb（`&sb`）查询完全并列，互不影响。详见下方「g0v0 查询」与「⚙️ 配置」。

> [!IMPORTANT]
> 原生谱面预览无需 FFmpeg；仅在原生渲染失败并回退旧完整视频链路时依赖
> [FFmpeg](https://ffmpeg.org/download.html)。可将 FFmpeg 加入 `PATH`，或通过
> `OSU_PREVIEW_FFMPEG_PATH` 指定可执行文件。

## 💿 安装

运行环境需要 Python 3.11–3.15、NoneBot2 2.6.0 及以上版本和 Pydantic 2。
安装插件时会自动安装 `osu-tools-py>=0.1.8` 和 `osu-beatmap-preview-py>=0.1.18,<0.2.0`。

<details>
<summary>使用 nb-cli 安装（推荐）</summary>

在 nonebot2 项目的根目录下打开命令行, 输入以下指令即可安装

```bash
nb plugin install nonebot-plugin-osubot
```

</details>

<details>
<summary>使用包管理器安装</summary>
在 nonebot2 项目的插件目录下, 打开命令行, 根据你使用的包管理器, 输入相应的安装命令

<details>
<summary>pip</summary>

```bash
pip install nonebot-plugin-osubot
```

</details>
<details>
<summary>pdm</summary>

```bash
pdm add nonebot-plugin-osubot
```

</details>
<details>
<summary>poetry</summary>

```bash
poetry add nonebot-plugin-osubot
```

</details>


打开 nonebot2 项目的 `bot.py` 文件, 在其中写入

```python
nonebot.load_plugin("nonebot_plugin_osubot")
```

</details>


## ⚙️ 配置

前往 [osu! 账号设置](https://osu.ppy.sh/home/account/edit) 创建 OAuth 应用，将客户端 ID 和客户端密钥写入 NoneBot 项目的 `.env` 文件：

```dotenv
OSU_CLIENT=你的客户端ID
OSU_KEY=你的客户端密钥
```

若需使用 `/friend` 好友功能，请在同一个 osu! OAuth 应用中将回调地址设置为
`https://mayumi.xyz/api/osubot/oauth/callback`。插件会通过公共中转站完成授权，无需新增配置或自行部署公网回调。

### 基础配置

| 配置项 | 必填 | 默认值 | 说明 |
| --- | :---: | --- | --- |
| `OSU_CLIENT` | 是 | 无 | osu! OAuth 客户端 ID |
| `OSU_KEY` | 是 | 无 | osu! OAuth 客户端密钥 |
| `SQLALCHEMY_DATABASE_URL` | 否 | `sqlite+aiosqlite:///db.sqlite3` | 数据库地址，详见 [NoneBot ORM 配置](https://nonebot.dev/docs/best-practice/database/) |
| `OSU_DISABLED_COMMANDS` | 否 | `[]` | 只停用列出的命令名或别名，忽略英文大小写，其他别名照常使用 |
| `OSU_PROXY` | 否 | 无 | 请求 osu! API 时使用的代理地址或代理配置 |
| `OSUTRACK_ENABLED` | 否 | `true` | 是否启用玩家信息定时追踪 |
| `OSUTRACK_DEFAULT_DAYS` | 否 | `365` | 历史查询的默认追踪天数 |
| `OSU_SCORE_HISTORY_ENABLED` | 否 | `true` | 是否采集官网排行榜无法查询的成绩历史 |
| `OSU_SCORE_HISTORY_SYNC_HOUR` | 否 | `2` | 每日采集小时（服务器本地时间，0–23） |
| `OSU_SCORE_HISTORY_CONCURRENCY` | 否 | `2` | 成绩采集并发数（1–20） |
| `OSU_SCORE_HISTORY_RECENT_LIMIT` | 否 | `200` | 每个活跃用户/模式检查的最近成绩数（1–1000） |
| `OSU_API_MAX_CONCURRENCY` | 否 | `8` | osu! API 总并发；至少为前台和后台各保留一个 worker |
| `OSU_API_FOREGROUND_RATE` | 否 | `8.0` | 交互查询每秒启动的最大请求数 |
| `OSU_API_BACKGROUND_RATE` | 否 | `1.0` | 历史采集每秒启动的最大请求数 |
| `OSU_API_QUEUE_SIZE` | 否 | `512` | 前台、后台各自的最大等待队列长度 |
| `OSU_API_MAX_RETRIES` | 否 | `3` | 网络错误、429 和 5xx 的最大重试次数 |
| `OSU_RENDER_MAX_CONCURRENCY` | 否 | `2` | Playwright 同时执行的最大绘图数（1–16） |
| `OSU_RENDER_QUEUE_SIZE` | 否 | `64` | Playwright 绘图等待队列的最大长度 |
| `OSU_RENDER_QUEUE_TIMEOUT` | 否 | `30.0` | 绘图请求允许排队的最长秒数 |
| `OSU_RENDER_TIMEOUT` | 否 | `180.0` | 单次 Playwright 绘图的最长执行秒数 |
| `G0V0_API_BASE` | 否 | `https://lazer-api.g0v0.top` | g0v0（咕哦服）服务器 API 地址，自建 g0v0-server 时可改为自己的域名 |
| `G0V0_CLIENT` | 否 | 无 | g0v0 服务器 OAuth 客户端 ID（在 g0v0 服务器 OAuth 应用管理页面注册获取） |
| `G0V0_KEY` | 否 | 无 | g0v0 服务器 OAuth 客户端密钥；未配置或获取 token 失败时自动以匿名方式查询公开数据 |

### 完整预览配置

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `OSU_PREVIEW_FFMPEG_PATH` | `PATH` 中的 FFmpeg | FFmpeg 可执行文件路径 |
| `OSU_PREVIEW_TAIKO_SKIN_PATH` | 无 | Taiko 皮肤目录，支持滚轮素材及其 `@2x` 版本；留空时使用内置样式 |
| `OSU_PREVIEW_FULL_SCALE` | `0.75` | Mania 完整视频缩放倍率，范围 0.5–1.0 |
| `OSU_PREVIEW_FULL_FRAME_INTERVAL` | `30` | Mania 完整视频帧间隔（毫秒），范围 20–50 |
| `OSU_PREVIEW_TAIKO_FULL_SCALE` | `0.5` | Taiko 完整视频缩放倍率 |
| `OSU_PREVIEW_TAIKO_FULL_FRAME_INTERVAL` | `30` | Taiko 完整视频帧间隔（毫秒） |
| `OSU_PREVIEW_STD_CATCH_FULL_SCALE` | `0.5` | osu!/Catch 完整视频缩放倍率 |
| `OSU_PREVIEW_STD_CATCH_FULL_FRAME_INTERVAL` | `30` | osu!/Catch 完整视频帧间隔（毫秒） |


### 原生谱面预览

插件通过 [osu-beatmap-preview-py](https://pypi.org/project/osu-beatmap-preview-py/)
在 Python 进程内调用 Rust 渲染器，支持四种模式以及 GIF、PNG、MP4 输出。
安装插件时会自动安装对应平台的预编译 wheel，无需下载可执行文件或新增配置；
原生渲染失败时会自动回退现有浏览器渲染链路。

NF、SD、PF 可分别与 DT 等模组组合使用。这三个模组只改变游玩时的失败条件，不影响预览速度。
PNG/GIF 预览优先通过
`osu_file` 传入 `data/osu/map/<setid>/<mapid>.osu`，复用已有缓存并按官网 checksum
刷新旧版本。MP4 需要谱面包内的音频资源，继续使用在线资源下载流程。

新增 `/回放分析`（`/replay`、`/ra`）支持四种模式的回放判定概览和动态片段：

```text
/ra 6086051920
/ra https://osu.ppy.sh/scores/6086051920
/ra peppy 4498112 +gif
/ra :m recent +fail +png
/ra user=2 bid=4498112 +mp4 times=30 duration=10
```

单个数字表示新版成绩 ID；指定玩家和谱面 ID 时查询该谱面最高分，不指定谱面时查询最近通过成绩。
省略玩家时使用绑定账号及其默认模式，`recent +fail` 包含未通过成绩。
模式和 Mods 从回放读取，`:模式` 仅控制玩家成绩查询。
默认 std 输出 GIF，其他模式输出全谱 PNG；显式指定 `+gif`/`+mp4` 时默认截取开头 10 秒，
可用 `times`、`duration` 指定区间，时长不超过 30 秒。
在线回放查询复用 `OSU_CLIENT`、`OSU_KEY` 配置，也支持上游的 `OSU_API_TOKEN`
或 `OSU_CLIENT_ID` / `OSU_CLIENT_SECRET` 环境变量，目标成绩必须有可访问的回放。
回放分析失败会直接提示原因；更多用法见 `/oh 回放`。

也支持直接上传 `.osr` 分析，覆盖 QQ 群文件上传通知、QQ 私聊文件消息和其他适配器提供的文件附件，无需绑定账号。
已上架谱面会由渲染器自动查找；自制或修改过的谱面按以下顺序提供原始文件：

1. 发送 `/ra 上传 +png`（也可使用 `+gif`、`+mp4`，以及 `times`/`duration`）。
2. 上传匹配的 `.osu`；视频可再上传包含对应谱面及音频的 `.osz`。
3. 上传 `.osr`，bot 自动分析。也支持在同一条消息中附带这些文件。

文件按 bot、会话和发送者隔离，暂存 10 分钟；期间可以用 `/ra 本地 +gif` 重新生成，
或对 AI 说“分析我刚上传的回放，只分析不要发图”。`.osr` 最大 64 MiB，`.osu` 16 MiB，`.osz` 128 MiB。
谱面必须与回放中的 MD5 匹配；`.osz` 中的匹配谱面会被单独读取，不解压到原始文件路径。

## ⚠️ 从 v6 升级到 v7

v7 将底层 ORM 从 tortoise-orm 迁移至 nonebot-plugin-orm，**数据库表名和结构发生了变化**，升级前需手动执行迁移脚本，否则数据将丢失。

**升级步骤：**

1. 停止 bot
2. 在 bot 根目录下运行迁移脚本：

```bash
# 默认 SQLite（自动从 .env 读取数据库地址）
python migrate.py

# 或手动指定数据库地址
python migrate.py sqlite:///db.sqlite3
python migrate.py postgresql://user:pass@localhost/dbname
python migrate.py mysql+pymysql://user:pass@localhost/dbname
```

3. 标记迁移版本：

```bash
nb orm stamp 68a04ea31d05
```

4. 升级插件后重启 bot

## 🎉 使用

首次使用请发送 `/bind <用户名、UID 或主页链接>` 绑定账号。发送 `/osuhelp` 可查看交互式帮助，发送 `/osuhelp 全部` 可查看完整指令说明。

同一群里多个机器人使用完全相同的命令时，可以在 `.env` 中设置 `OSU_DISABLED_COMMANDS='["ra","sc","sl","md","update"]'` 并重启。例如停用 `ra` 后仍可用 `/replay` 分析回放，用 `/mra` 查询比赛评分。默认保留全部命令。

命令名和别名必须完整匹配。参数以字母或汉字开头时要留空格，如 `/info peppy` 和 `/推荐 风格`。序号、范围、模式和 Mods 可以直接跟在命令后，如 `/bp5`、`/bp+HD`、`/info：m` 和 `/mode:4 &sb`，也可以保留空格。

```text
/命令 [玩家] [序号或范围]:[模式] [+Mods] [&sb]
```

模式简称：`o`/`0` = osu!、`t`/`1` = Taiko、`c`/`2` = Catch、`m`/`3` = Mania。未指定玩家或模式时，使用当前用户绑定账号的默认设置。官网成绩查询默认包含 lazer 与 stable 成绩，无需切换；成绩图会逐条标注来源。

### 常用指令

| 分类 | 指令 | 说明 |
| --- | --- | --- |
| 账号 | `/bind`、`/unbind`、`/mode` | 绑定账号与设置默认模式 |
| 资料 | `/info`、`/mu`、`/rank`、`/update` | 玩家资料、主页、群内 PP 排名和资料刷新 |
| 最佳成绩 | `/bp`、`/bl`、`/nb`、`/bpa` | 单条 BP、BP 列表、新增 BP 与 BP 分析 |
| 第一名成绩 | `/first [序号或范围]` | 查询玩家在谱面排行榜上的第一名成绩（仅 osu! 官网） |
| 最近成绩 | `/re`、`/rl`、`/pr`、`/pl` | 最近游玩、最近通过成绩及其列表 |
| 谱面成绩 | `/sc [mapid]`、`/sl [mapid]` | 查询单条成绩，或列出该谱面各 Mod 组合的最佳成绩 |
| 历史 | `/hs [#天数]` | 查询 PP 与排名历史 |
| 谱面 | `/m`、`/bm`、`/bg`、`/dl` | 难度信息、谱面集、背景与谱面下载 |
| 预览 | `/预览`、`/完整预览`、`/vp` | 普通预览、全谱预览和完整预览视频 |
| 回放 | `/回放分析`、`/replay`、`/ra` | 回放判定概览、摘要及 GIF/MP4 片段 |
| 多人 | `/mp <matchid>`、`/rt <matchid>` | 多人比赛详情与多人房评分 |
| 其他 | `/推荐`、`/md`、猜歌指令 | 谱面推荐、成就查询与猜歌游戏 |

常用查询也支持 YumuBot 风格的简写。例如 `/b5`、`/b#5` 和 `/b #5` 都能查第 5 条 BP。

| 成绩查询 | 单条 | 列表 |
| --- | --- | --- |
| 最佳成绩 | `/b` | `/bs` |
| 最近游玩（含未通过） | `/r` | `/rs` |
| 最近通过 | `/p` | `/ps` |
| 指定谱面 | `/s` | `/ss` |

`/r 3` 查最近第 3 次游玩，`/p #3` 查最近第 3 次通过。`/bs 5` 列出前 5 条 BP，`/rs #3-5` 列出最近第 3 至 5 次游玩。`/rs 5 +HD` 列出最近 5 条仅使用 HD 的成绩。用 `uid=2` 指定游戏账号，用 `qq=12345678` 指定群友绑定的账号。官网资料默认对比前一天，`/i peppy 7` 和 `/i peppy #7` 都对比 7 天前的数据。

- `/t 7` 查近 7 天新增的 BP，`/t 2-7` 排除最近 24 小时，`/t 0` 查近 999 天。
- `/bf` 推算理论 FC，`/bf 2` 或 `/bf #2` 查看第 2 页，每页 12 条。四个模式都取最多 200 条 BP，按理论 PP 重新排名。单曲显示未加权的变化，页首显示重排后按 0.95 逐名衰减的总 PP 变化。
  - 四个模式都纳入有 miss 且数量不超过谱面最大连击数 1% 的成绩。
  - 标准和太鼓还纳入零 miss 但连击低于最大连击数 98%（四舍五入）的成绩。标准保留 100 和 50 判定，太鼓保留「可」。
  - 接水果只用上述 1% 条件，补齐水果与大果，保留小果粒漏接。
  - 键盘还纳入 100、50 和 miss 合计不超过最大连击数 3% 的成绩。按原有 MAX 和 300 的比例分配补回的判定，保留 200、100 和 50。
- `/m 123 98 500 2` 按谱面 123、98% 准确率、500 连击和 2 次失误估算 PP。`b123` 指定谱面，`s123` 指定谱面集。`/m s123`、`/s s123` 取星数最高的难度，`/a s123` 直接试听谱面集。
- `/s scoreid=123456789` 和 `/s https://osu.ppy.sh/scores/123456789` 直接查该条成绩。裸数字达到一亿也按成绩 ID 处理。旧版 `/scores/模式/编号` 的编号与新版不同，遇到这种链接会提示改用新版。请一次只填一个成绩编号。
- 带命令的链接按命令执行，单发谱面链接会自动出图。`/m https://osu.ppy.sh/b/123+HD` 和 `/m 123 +HD` 的效果相同。无效链接不会覆盖群内记录。
- `/bg 123 456` 一次取多张背景，`/mu peppy, uid=3` 返回多个主页。`/f` 和 `/friends` 默认取 20 位好友，最多 100 位。`/friend` 保留原来的 50 位上限。

不带参数时，`/bs`、`/rs`、`/ps`、`/ss` 默认列出 20 条，`/bl`、`/rl`、`/pl` 默认列出 30 条。发送 `/h` 查看全部简写，或用 `/h bs` 查看成绩查询的详细用法。

`/rs` 和 `/rl` 会在未通过的成绩封面上显示进度。进度按已判定的物件比例估算，PPY.SB 按游玩时长估算。数据不足时不显示百分比。

### 成绩条件搜索

BP、最近游玩、最近通过、榜一和指定谱面成绩都先筛选再取序号或范围。不同字段同时满足，同一字段的多个等值条件满足其中一个即可。

| 命令 | 返回结果 |
| --- | --- |
| `/bs rank=A rank=S pp>=300` | 评级为 A 或 S，且显示 PP 至少为 300 的 BP |
| `/rs 98a+ 5-7* #2-5` | 准确率至少 98%、星数在 5 到 7 之间的最近成绩中，第 2 到 5 条 |
| `/ps rank>=A length>3:30` | 评级至少为 A、时长超过 3 分 30 秒的通过成绩 |
| `/bs mod=HD` | 包含 HD 的成绩，HDHR 也算 |
| `/bs +HD` 或 `/bs mod==HD` | 仅 HD，忽略 CL |
| `/s 123 acc>=98` | 谱面 123 上满足条件的最高 PP 成绩 |
| `/ss acc>=98` | 群内上一张谱面中，发命令的人符合条件的成绩，按时间倒序排列 |

`/b`、`/bp`、`/r`、`/recent`、`/p`、`/pass` 带筛选条件或 Mods 且省略序号时会列出匹配项，指定 `#2` 则查第 2 条。可连写 `/r rank=A#2`、`/r acc>95+HD`、`/r acc>95+4K`、`/r acc>95&sb`、`/r 98a+#2` 和 `/bs acc>=98,pp>200`。未指定模式时，`mf`、`md`、`ml` 自动选择接水果，`rate` 自动选择 mania。

`/s` 选符合条件的最高 PP 成绩，`/s #2` 按 `/ss` 的时间倒序取第 2 条。`/ss` 带条件或 Mods 时默认取前 100 条。`/sc` 和 `/score` 无筛选时保留原来的最佳成绩查询。`/bs`、`/rs`、`/ps`、`/ss` 也可写成 `/bests`、`/recents`、`/passes`、`/scores`。只匹配一条时会发送单张成绩图，并更新群内谱面记录。`/bs 0` 和 `/bests 0` 最多查 200 条，`/rs 0`、`/ps 0` 及对应英文全称最多查 100 条。

- 常用缩写有 `r` 星数、`k` 评级、`a` 曲师、`c` 谱师、`b` 谱面 ID、`s` 谱面集 ID、`m` Mods、`x` 失误、`cb` 连击、`diff` 难度名和 `v` 客户端。
- 文本用 `=` 查包含，`==` 查完全相同，`!=` 排除，`~` 正则搜索，`~=` 模糊匹配。带空格时加引号，如 `title=="Freedom Dive"`。`tag=anime` 匹配完整标签。
- `acc>=0.98`、`acc>=98`、`acc>=9800` 都表示至少 98%。`r=6` 查 6 星段，`r>=6 r<7` 也能表达同一范围。PP 四舍五入后比较。`cb>=0.95` 表示至少达到谱面最大连击的 95%。
- 数值简写支持 `300pp+`、`98a+`、`5-7*`、`7d` 和 `24h`。`fc` 以零失误为准，`-DT` 排除 DT，`=HDHR` 精确匹配 HDHR。
- 还可以使用 `host`、`guest`、`genre`、`language`、`source`、`replay`、`total`、`rate`（Mania 彩黄比）、`mf`、`md`、`ml`（Catch 漏大果、中果和小果）。`kw` 搜索关键词，`speed` 查倍速。
- `alias` 读取数据源提供的别名和本地按谱面集 ID 配置的别名。例如在 `.env` 中配置 `OSU_BEATMAP_ALIASES='{"12345":["别名一","别名二"]}'`。`title` 和 `any` 也会匹配这些别名。

动图猜歌：发送 `/GIF猜歌`（也支持 `/gif猜歌`、`/动图猜歌` 或 `/谱面猜歌 +GIF`），
从玩家的 BP 中抽取谱面并生成 GIF 题面，支持 std、taiko、catch、mania 四种模式。
例如 `/GIF猜歌 :3` 使用 mania 模式；发送 `/谱面提示` 获取提示，直接发送曲名作答。
与普通谱面猜歌共用一局游戏，题面生成后有 5 分钟答题时间。
谱面猜歌四种模式统一使用 `osu-beatmap-preview-py` 渲染：默认 std 输出 GIF，其他模式输出 PNG；
添加 `+gif` 时均输出 GIF。渲染失败会结束本次游戏并提示重试。

示例：

```text
/bind peppy
/bp 5:o +HDHR
/bl 31-60:m
/first peppy 1-20:o
/sc 3783810
/sl 3783810
/bpa
/预览 3783810 +gif
/完整预览 3783810
/mp 123456789
```

群里有人发 `/pr`、`/r` 或 `/bp` 后，其他群友就能直接发 `/map` 查谱面、发 `/bg` 取背景，无需绑定账号。机器人选中成绩后就能响应后续指令，无需等成绩图生成完毕。`/bs`、`/rs`、`/ps` 等查询只返回一条成绩时也一样，返回多条时保留原来的选图。各群的记录独立，保留 30 分钟。

- 发 `/bg 3783810` 后，可直接发 `/s` 查自己在这张谱面上的成绩，无需等背景图发出。`/bm`、`/dl`、`/反键` 收到带难度的链接时，也会记住这个难度。
- 同一进程内的 OneBot V11 机器人按 QQ 群共享选图、比赛记录和猜歌进度。群文件回放分析成功后，如果能识别出谱面编号，也可以接着发 `/s`。不同群和私聊互不影响。
- `/bg`、`/au`、`/预览`、`/vp` 可接着看背景、试听或预览。`/s`、`/ss` 查发命令的人在这张图上的成绩，`/ra best` 查对应的最佳回放。
- `/bm`、`/dl`、`/反键` 使用对应的谱面集。`/倍速 1.2`、`/cv --rate 1.2` 使用当前难度。显式传入 ID 时优先使用该 ID。
- 比赛 ID 也按群单独记忆，例如一人发 `/mp 3985712`，另一人发 `/mra` 即可查看同场评分。查过 lazer 房间后，`/mra` 和 `/rt` 会沿用房间号，`/mp` 仍可查看上一次的普通比赛。
- `/mra m123` 查比赛，`/mra r123` 查 lazer 房间。`/mra m123 skip=1 ignore=1 remove=3,5 e1.5` 跳过首局和末局，剔除第 3、5 局，EZ 分数乘 1.5。加 `:r` 时先按谱面去重，每张保留最后一局，再从 1 开始编号。加 `:f` 只排除未通过的成绩，保留同局其他人的有效分数。

### ppysb 查询

使用 `/sbbind <玩家>` 绑定 ppysb 账号，然后在普通查询末尾添加 `&sb`，例如 `/info &sb`、`/bl :4 &sb`。使用 `/mode :4 &sb` 可以设置独立的 ppysb 默认模式。SB 模式 `0`–`3` 对应四种常规模式，`4`–`6` 对应 Relax，`8` 对应 Autopilot。`/fix &sb` 支持常规模式 `0`–`3`；RX/AP 使用私服专用 PP 算法，暂不支持理论 FC。

### g0v0 查询

使用 `/gubind <玩家>` 绑定 g0v0（咕哦服）账号，然后在普通查询末尾添加 `&gu` 即可切换到 g0v0 服务器，例如：

```text
/gubind Chestnut         绑定 g0v0 账号
/info &gu                查询已绑定 g0v0 玩家资料
/bl :4 &gu                查询 RX std BP 1–30
/rl :5 &gu                查询 RX taiko 最近游玩
/sc <mapid>:6 &gu        查询 RX catch 谱面成绩
/guunbind                解除 g0v0 账号绑定
```

g0v0 模式 `0`–`3` 对应 std/taiko/catch/mania，`4`/`5`/`6`/`8` 对应 RX std / RX taiko / RX catch / AP std。其他成绩查询与分析指令（`/bp`、`/bl`、`/re`、`/rl`、`/pr`、`/pl`、`/sc`、`/sl`、`/first`、`/bpa` 等）均支持 `&gu` 后缀；`/fix &gu` 支持常规模式 `0`–`3`，RX/AP 因使用私服专用 PP 算法暂不支持。g0v0 API 目前不提供 PP/排名历史快照，因此 `/hs` 仅支持 osu! 官网。g0v0 的 OAuth 配置见上方「⚙️ 配置」的 `G0V0_*` 项。

### AI 自然语言调用（可选）

如果同一个 NoneBot 项目中安装并加载了 `nonebot-plugin-ai-groupmate`，本插件会自动向 ai-groupmate 注册 osu 查询工具。用户可以通过自然语言让 AI 调用 osubot 的查询能力，而不是直接输入固定命令。

没有安装或没有加载 `nonebot-plugin-ai-groupmate` 时，本功能会自动跳过，不影响 osubot 原有指令使用。

示例：

```text
@bot 查我的 bp1
@bot 查我的榜一 1-20
@bot 查我的 info
@bot 查 peppy 的 bp1
@bot 查 WhiteCat 的 bp 1-20
@bot 查 @群友 的 bp1
@bot 查我在 3783810 这张图上的成绩
@bot 查我 Freedom Dive 这张图打了多少
@bot 查我的 pp 历史
@bot 分析我的 bp 构成
@bot 给我推荐谱面
@bot 发一下我的 osu 主页
@bot 查 match 123456789
@bot 查 match 123456789 的 rating
@bot 预览谱面 3783810
@bot 分析我最近一局的回放
@bot 分析我最近一次 mania 游玩，包含失败，只看 PNG
@bot 分析成绩 6086051920 的回放
@bot 提取谱面 3783810 的背景
@bot 查成就 Non-stop Dancer
```

账号与模式规则：

- 用户说“我/我的/自己”或未指定玩家时，使用当前发言用户通过 `/bind` 绑定的 osu 账号。
- 消息里 `@群友` 时，优先使用被 @ 群友绑定的 osu 账号。
- 查询绑定用户时会使用绑定记录中的默认模式，官网成绩默认包含 lazer 与 stable 成绩。
- 明确指定 osu 用户名时会查询该玩家并优先使用其 osu! 默认游玩模式；也可以在自然语言里明确指定 `std`、`taiko`、`ctb` 或 `mania` 覆盖默认值。
- 只提供歌名、艺术家、谱师或难度名查询成绩时，AI 会优先匹配准确标题和难度名：只有一个难度有成绩时直接发送成绩图，多个难度有成绩时发送与 BP 列表相同风格的图片列表。
- 按名称查询成绩时也支持直接评价发挥：图片照常发送，AI 使用工具返回的结构化成绩分析，不再回读图片。
- AI 查询 BP 范围或筛选列表时也遵循同一规则：筛选结果只有一条就发送单张成绩图，多条才发送列表图。
- AI 回放分析默认查询绑定账号默认模式下最近一条已通过成绩，可指定成绩链接、玩家、谱面、模式和输出格式；要求包含失败时再查询未通过成绩。工具返回结构化判定数据供 AI 分析，明确不要发图时可只返回数据。

如果用户只是要求查询，AI 会调用工具发出图片后结束；如果用户同时要求评价，例如：

```text
@bot 查我的 bp1，我打得怎么样
@bot 分析一下 @群友 的 bp1
@bot 看看我 recent 发挥如何
@bot 评价一下我的 bp1-200
```

评价/分析类请求，工具会直接把 osu API 返回的结构化数据（成绩、玩家资料、pp/rank 历史、推荐谱面、比赛评分等）转成文本返回给 AI，AI 基于这些数据给出评价；图片只作为发给用户的展示物，不作为 AI 的分析数据源。因此即使主聊天模型不支持图片输入（非多模态），也能正常完成分析，无需依赖图片回读。

分析整体 BP（如 bp1-200）时，AI 会先发送 BP 列表图，再分页读取各段 BP 的结构化数据（每次最多 20 条）进行整体评价。


## 💡 贡献

如果遇到任何问题，欢迎提各种issue来反馈bug
你也可以加群(228986744)来进行反馈！
![1665504476458_temp_qrcode_share_9993](https://user-images.githubusercontent.com/30517062/195143643-5c212f4e-5ee2-49fd-8e71-4f360eef2d46.png)
