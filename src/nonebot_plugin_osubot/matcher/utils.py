import re
from contextlib import nullcontext

from nonebot.internal.params import Depends
from nonebot_plugin_alconna import At, UniMsg
from nonebot.typing import T_State
from nonebot.internal.adapter import Event
from nonebot_plugin_orm import get_session

from .registration import CommandArgs
from .map_context import PendingScoreMap, score_map_query
from ..utils import BEATMAP_URL_PATTERN, BEATMAPSET_URL_PATTERN, mods2list, parse_score_link
from ..api import get_server, get_uid_by_name, osu_api
from ..bindings import find_binding, get_binding_spec
from ..server import ModeVariant
from ..score_filters import FILTER_KEYS, field_name
from ..exceptions import NetworkError

_OPERATOR = r"!=|>=|<=|~=|==|=|>|<|~"
_QUOTED = r""""[^"]*"|'[^']*'"""
FILTER_PATTERN = (
    rf"title\s*({_OPERATOR})\s*({_QUOTED}|.*?)(?=\s*(?:[:：+#]|\d+\s*-\s*\d+|\w+\s*(?:{_OPERATOR})|$))|"
    rf"(\w+)\s*({_OPERATOR})\s*({_QUOTED}|[^\s,，]+)"
)
pattern = (
    r"[:：]\s*(\w+)|[\+＋]\s*([\w,，]+)|"
    r"(?:[#＃]\s*)?(\d+\s*-\s*\d+)|[#＃]\s*(\d+)|[＆&]\s*(\w+)|" + FILTER_PATTERN
)

SCORE_NUMBER_COMMANDS = {"bp", "pfm", "recent", "pr", "rl", "pl", "tbp", "first", "fix"}
SCORE_FILTER_COMMANDS = (SCORE_NUMBER_COMMANDS - {"fix"}) | {"score", "scorelist"}


# Expanded Yumu names have exactly the same range and single-result semantics as their short forms.
_SCORE_ALIASES = {
    "best": "b",
    "bests": "bs",
    "bps": "bs",
    "recent": "r",
    "recents": "rs",
    "pass": "p",
    "passes": "ps",
    "scores": "ss",
}


def _apply_list_range(state: T_State) -> None:
    if state["range"]:
        return
    alias = state["command_name"]
    number = state["target"]
    if number == "0" and alias in {"b", "bs", "r", "rs", "p", "ps"}:
        state["range"] = "1-200" if alias in {"b", "bs"} else "1-100"
    elif state["canonical_command"] in {"pfm", "rl", "pl"}:
        if number is not None:
            state["range"] = f"1-{number}"
        elif alias in {"bs", "rs", "ps"} and not (state["query"] or state["mods"]):
            state["range"] = "1-20"


def _resolve_query_platform_user_id(event: Event, msg: UniMsg) -> str:
    """选择命令查询目标；跳过 bot 自己与 @all，只取第一个真实群友。"""
    sender_id = str(event.get_user_id())
    bot_id = str(getattr(event, "self_id", ""))
    if not msg.has(At):
        return sender_id
    for mention in msg.get(At):
        target = str(mention.target).strip()
        if target and target.lower() != "all" and target != bot_id:
            return target
    return sender_id


_SYMBOLS = str.maketrans(
    {
        "＝": "=",
        "！": "!",
        "＞": ">",
        "＜": "<",
        "％": "%",
        "≥": ">=",
        "≤": "<=",
        "≠": "!=",
        "≌": "==",
        "≈": "=",
    }
)


def extract_bp_shorthands(arg: str, conditions: list[tuple[str, str, str]]) -> str:
    """Extract whole-token score filters without consuming quoted titles or usernames."""
    quoted = []

    def protect(match: re.Match) -> str:
        quoted.append(match[0])
        return f"\x00{len(quoted) - 1}\x00"

    arg = re.sub(_QUOTED, protect, arg.replace("\x00", "")).translate(_SYMBOLS).replace("<>", "!=")
    arg = _split_compact_filters(arg)
    # A spaced field expression such as "m =HD" must not become the standalone "=HD".
    arg = re.sub(r"(?<!\S)(\w+)\s+(?==\w)", lambda m: m[1] if m[1].lower() in FILTER_KEYS else m[0], arg)

    def add(pattern: str, callback) -> None:
        nonlocal arg

        def replace(match: re.Match) -> str:
            conditions.append(callback(match))
            return " "

        arg = re.sub(pattern, replace, arg, flags=re.IGNORECASE)

    add(
        r"(?<!\S)(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\*(?!\S)",
        lambda match: ("stars", "=", f"{match[1]}..{match[2]}"),
    )

    metric_fields = {
        "pp": "pp",
        "p": "pp",
        "acc": "accuracy",
        "a": "accuracy",
        "star": "stars",
        "sr": "stars",
        "s": "stars",
        "*": "stars",
    }

    def metric_condition(match: re.Match) -> tuple[str, str, str]:
        operator = {"+": ">=", "-": "<="}.get(match[3], "=")
        return metric_fields[match[2].lower()], operator, match[1]

    add(
        r"(?<!\S)(\d+(?:\.\d+)?)(pp|acc|star|sr|p|a|s|\*)([+-]?)(?!\S)",
        metric_condition,
    )
    add(r"(?<!\S)(\d+(?:\.\d+)?)d(?!\S)", lambda match: ("days", "<=", match[1]))
    add(r"(?<!\S)(\d+(?:\.\d+)?)h(?!\S)", lambda match: ("hours", "<=", match[1]))
    add(r"(?<!\S)fc(?!\S)", lambda _match: ("fc", "=", "true"))
    add(r"(?<!\S)nofc(?!\S)", lambda _match: ("fc", "=", "false"))
    add(r"(?<!\S)-([a-z0-9]{2,})(?!\S)", lambda match: ("mods", "!=", match[1]))
    add(r"(?<!\S)=([a-z0-9]{2,})(?!\S)", lambda match: ("mods", "==", match[1]))
    return re.sub(r"\x00(\d+)\x00", lambda m: quoted[int(m[1])], arg)


def parse_bp_filter_text(arg: str) -> tuple[list[tuple[str, str, str]], str]:
    """Parse the same filter expressions accepted by /bp and /bl."""
    conditions: list[tuple[str, str, str]] = []
    arg = extract_bp_shorthands(arg, conditions)
    for match in re.findall(FILTER_PATTERN, arg):
        if match[1]:
            conditions.append(("title", match[0], match[1].strip().strip("\"'")))
        elif match[2]:
            conditions.append((match[2], match[3], match[4].strip().strip("\"'")))
    return conditions, re.sub(FILTER_PATTERN, "", arg).strip()


_PLAYER = re.compile(
    rf"{_QUOTED}|(?<!\S)(?:(uid|userid|qq)\s*=\s*|(?:https?://)?osu\.ppy\.sh/(?:users|u)/)(?:(\d{{1,18}})/?(?=$|[\s:#&+]))?",
    re.I,
)


def player_selector(arg: str) -> tuple[str, str | None, str | None]:
    selectors = [m for m in _PLAYER.finditer(arg) if m[1] or m[2]]
    if not selectors:
        return arg, None, None
    m = selectors[0]
    if len(selectors) != 1 or not m[2] or not int(m[2]):
        return arg, "invalid", None
    return arg[: m.start()] + " " + arg[m.end() :], (m[1] or "uid").lower(), m[2]


def _split_compact_filters(arg: str) -> str:
    """Separate suffixes before shorthand recognition. Quoted values are already protected."""
    arg = re.sub(rf"[,，](?=\s*\w+\s*(?:{_OPERATOR}))", " ", arg)
    return re.sub(
        r"(?<=[^\s=~!<>])(?=#\d|[+＋][a-z0-9]{2}|&\w|:(?:[0-8otcm]|mania|osu|taiko|catch)\b)",
        " ",
        arg,
        flags=re.I,
    )


_MAP_COMMANDS = {"map", "bmap", "au", "预览"}
_MAP_QUERIES = _MAP_COMMANDS | {"score", "scorelist"}
_MAP_REFERENCE = re.compile(
    rf"(?<!\S)(?:(?:{BEATMAPSET_URL_PATTERN.pattern}|{BEATMAP_URL_PATTERN.pattern})/?(?:\?\S*)?"
    r"|(?P<kind>beatmapset|set|s|beatmap|b)\s*(?P<number>\d+))(?=$|[\s:+＋&]|#\d)",
    re.I,
)


def _extract_map_reference(arg: str, unquoted: str) -> tuple[str, str | None, str | None]:
    matches = list(_MAP_REFERENCE.finditer(unquoted))
    if len(matches) > 1:
        raise ValueError("请只指定一个谱面或谱面集")
    bid = sid = None
    if matches:
        match = matches[0]
        if match["kind"]:
            if match["kind"].lower() in {"s", "set", "beatmapset"}:
                sid = match["number"]
            else:
                bid = match["number"]
        else:
            sid, set_bid, direct_bid = match.group(1, 2, 3)
            bid = set_bid or direct_bid
        arg = arg[: match.start()] + " " + arg[match.end() :]
        unquoted = unquoted[: match.start()] + " " + unquoted[match.end() :]
    if "osu.ppy.sh/" in unquoted.lower():
        raise ValueError("请输入有效的谱面编号或链接")
    return arg, bid, sid


def _map_target(arg: str, state: T_State) -> str:
    command = state["canonical_command"]
    # Keep offsets intact while looking for identifiers outside quoted filters.
    unquoted = re.sub(_QUOTED, lambda match: " " * len(match[0]), arg)
    if command in {"score", "scorelist"} and "osu.ppy.sh/scores/" in unquoted:
        score_id = parse_score_link(arg.strip())
        if score_id:
            state["score_id"] = int(score_id)
            return ""
    arg, bid, sid = _extract_map_reference(arg, unquoted)
    state["explicit_map_id"] = bool(bid or sid)
    if sid:
        state["set_id"] = sid
    if command == "bmap":
        state["map_for_set"] = bid
        state["target"] = sid or bid
    else:
        state["target"] = bid
    return arg


async def _select_map(state: T_State, request: PendingScoreMap) -> None:
    """Reserve the command's place before any network or account lookup."""
    from ..api import get_beatmapsets_info

    state["score_map_request"] = request
    if state.get("score_id"):
        return  # draw_score_by_id selects the map when it receives the score.
    command = state["canonical_command"]
    sid = state.get("set_id")
    if bid := state.get("map_for_set"):
        request.select(bid, sid)
        if not sid:
            state["target"] = str((await osu_api("map", map_id=int(bid)))["beatmapset_id"])
    elif command == "bmap":
        request.select(None, state["target"])
    else:
        if sid and not state["target"] and command != "au":
            maps = (await get_beatmapsets_info(int(sid))).beatmaps
            if not maps:
                raise NetworkError("谱面集中没有可用难度")
            state["target"] = str(max(maps, key=lambda bm: bm.difficulty_rating).id)
        request.select(state["target"], sid)


def _map_arguments(arg: str, state: T_State) -> None:
    values = arg.split()
    if not state["target"] and not state.get("set_id") and values and values[0].isdigit():
        state["target"] = values.pop(0)
    if not values:
        return
    if state["canonical_command"] != "map" or not (state["target"] or state.get("set_id")):
        state["error"] = "请输入有效的谱面编号或链接"
        return
    fields = ["acc", "combo", "miss"]
    if len(values) > len(fields):
        state["error"] = "用法：/m 谱面编号 [准确率 连击 失误]"
        return
    for field, value in zip(fields, values):
        value = value.rstrip("%％xX")
        if field == "acc" and re.fullmatch(r"\d+(?:\.\d+)?", value):
            acc = float(value)
            value = str(acc * 100 if acc <= 1 else acc / 100 if acc > 1000 else acc / 10 if acc > 100 else acc)
        state["query"].append((field, "=", value))


def _parse_options(arg: str, state: T_State) -> tuple[str, str | None]:
    """Separate common suffixes and filters from the positional arguments."""
    hash_number = None
    matches = re.findall(pattern, arg)
    for match in matches:
        if match[0]:
            state["mode"] = match[0]
            state["mode_explicit"] = True
        if match[1]:
            state["mods"].extend(mods2list(match[1]))
        if match[2]:
            low, high = (int(value.strip()) for value in match[2].split("-"))
            state["range"] = f"{min(low, high)}-{max(low, high)}"
        if match[3]:
            hash_number = match[3]
        if match[4]:
            try:
                state["source"] = get_server(match[4]).id
            except ValueError as error:
                raise ValueError(f"未知服务器：{match[4]}，可用 osu、sb 或 gu") from error
        if match[6]:
            state["query"].append(("title", match[5], match[6].strip().strip("\"'")))
        if match[7]:
            value = match[9].strip().strip("\"'")
            state["query"].append((match[7], match[8], value))
    return re.sub(pattern, "", arg), hash_number


def _parse_numbers(arg: str, state: T_State, hash_number: str | None) -> str:
    """Interpret numbers as map parameters, ranks, or days according to the command."""
    command = state["canonical_command"]
    uses_score_number = command in SCORE_NUMBER_COMMANDS
    if command in {"score", "scorelist"} and hash_number is not None:
        if int(hash_number) <= 0:
            state["error"] = "成绩序号应为正整数"
        elif command == "scorelist":
            state["range"] = f"1-{hash_number}"
        else:
            state["score_index"] = int(hash_number)
    elif not uses_score_number:
        state["day"] = int(hash_number or 0)
    # An explicit index or range leaves digits in the player's name intact.
    if command in _MAP_COMMANDS:
        _map_arguments(arg, state)
        if hash_number or state["range"] or (state["query"] and command != "map"):
            state["error"] = "无法识别谱面参数，请检查编号和模式"
        arg = ""
    elif uses_score_number and hash_number is not None:
        state["target"] = hash_number
    elif not state.get("explicit_map_id") and (not state["range"] or command == "tbp" or not uses_score_number):
        numbers = list(re.finditer(r"(?<!\S)\d+(?!\S)", arg))
        if numbers:
            target = max(numbers, key=lambda n: int(n[0])) if command in {"score", "scorelist"} else numbers[-1]
            state["target"] = target[0]
            arg = arg[: target.start()] + arg[target.end() :]
    if command in {"info", "history"} and hash_number is None:
        default_days = int(command == "info" and state["source"] == "osu")
        state["day"] = int(state["target"] or default_days)
        state["target"] = None
    return arg.strip()


def _parse_direct_score(state: T_State, name: str, selector: str | None, hash_number: str | None) -> None:
    error = "请单独提供有效的官网成绩编号或链接"
    if not state.get("explicit_map_id") and int(state["target"] or 0) >= 100_000_000:
        state["score_id"] = int(state["target"])
        state["target"] = None
    if not state["target"] and not state.get("set_id") and "score_id" not in state:
        for field, op, value in state["query"]:
            if op in {"=", "=="} and field_name(field, value) == "score_id":
                if len(state["query"]) != 1 or not value.isdecimal():
                    raise ValueError(error)
                state["score_id"] = int(value)
                state["query"] = []
                break
    if "score_id" not in state:
        return
    extra = any(state[key] for key in ("query", "mods", "target", "range", "mode_explicit"))
    if not state["score_id"] or state["source"] != "osu" or extra or hash_number or name or selector:
        raise ValueError(error)


def _set_binding(state: T_State, user_data) -> None:
    state["user"] = user_data.osu_id if user_data else 0
    state["username"] = user_data.osu_name if user_data else ""
    state["bound_user"] = state["user"]
    state["bound_mode"] = str(user_data.osu_mode) if user_data else "0"
    state["bound_username"] = state["username"]
    if not state["mode_explicit"]:
        state["mode"] = state["bound_mode"]


def _initialize_query(state: T_State) -> None:
    state["mode"] = "0"
    state["mode_explicit"] = False
    state["mods"] = []
    state["range"] = None
    state["day"] = 0
    state["source"] = "osu"
    state["query"] = []
    state["target"] = None
    # 官网查询统一使用当前成绩集合（lazer + stable）。
    state["is_lazer"] = True


async def _resolve_player(
    state: T_State, name: str, selector: str | None, player_id: str | None, qq: str, official
) -> None:
    command = state["canonical_command"]
    if selector in {"uid", "userid"}:
        state["user"] = int(player_id)
        state["username"] = player_id
        if name:
            state["error"] = "指定 UID 后请勿同时输入玩家名"
            return
    elif name:
        if selector == "qq":
            state["error"] = "指定 QQ 后请勿同时输入玩家名"
            return
        state["username"] = name
        try:
            user = await get_uid_by_name(name, state["source"])
            state["user"] = user
        except NetworkError:
            state["error"] = f"在 {get_server(state['source']).label} 服务器没有找到用户: {name}"
    server = get_server(state["source"])
    if command not in _MAP_COMMANDS and not name and selector not in {"uid", "userid"}:
        binding = official if server.id == "osu" else await find_binding(server.id, qq, session_factory=get_session)
        binding_spec = get_binding_spec(server.id)
        if binding:
            state["user"] = binding.osu_id
            state["username"] = binding.osu_name
            if not state["mode_explicit"]:
                state["mode"] = binding_spec.mode_of(binding)
        else:
            state["error"] = binding_spec.missing_message


def _resolve_mode(state: T_State) -> None:
    command = state["canonical_command"]
    server = get_server(state["source"])
    if command in SCORE_FILTER_COMMANDS and not state["mode_explicit"]:
        fields = {field_name(k, v) for k, _, v in state["query"]}
        if fields & {"missed_fruit", "missed_drop", "missed_droplet"}:
            state["mode"] = "2"
        elif "rate" in fields:
            state["mode"] = "3"
    try:
        state["mode"] = server.parse_mode(state["mode"]).legacy_key
    except ValueError:
        supports_special_modes = any(mode.variant != ModeVariant.STANDARD for mode in server.descriptor.modes)
        if supports_special_modes:
            state["error"] = (
                "模式应为0-8(没有7)！\n0: std\n1: taiko\n2: ctb\n3: mania\n4: RX std\n5: RX taiko\n6: RX ctb\n8: AP std"
            )
        else:
            state["error"] = "模式应为 std、taiko、catch、mania，或数字 0-3"


def split_msg():
    async def dependency(event: Event, state: T_State, msg: UniMsg, arg: CommandArgs):
        qq = _resolve_query_platform_user_id(event, msg)
        arg = arg.extract_plain_text().strip().translate(str.maketrans("＝：＆＃", "=:&#"))
        command = state["canonical_command"]
        if command == "mu" and arg:
            state["profile_targets"] = [name.strip() for name in re.split(r"[,，、\n]+", arg) if name.strip()]
            yield
            return
        arg, selector, player_id = player_selector(arg)
        if selector == "qq":
            qq = player_id
        _initialize_query(state)
        try:
            if selector and command in _MAP_COMMANDS:
                raise ValueError("请指定谱面编号或链接，不能使用玩家编号")
            if selector == "invalid":
                raise ValueError("请只指定一个有效的玩家 UID 或 QQ 号")
            if command in _MAP_QUERIES:
                arg = _map_target(arg, state)
            if command in SCORE_FILTER_COMMANDS:
                arg = extract_bp_shorthands(arg, state["query"])
            arg, hash_number = _parse_options(arg, state)
            name = _parse_numbers(arg, state, hash_number)
            if command in {"score", "scorelist"}:
                _parse_direct_score(state, name, selector, hash_number)
        except ValueError as error:
            state["error"] = str(error)
        if "error" in state:
            yield
            return
        if command in SCORE_FILTER_COMMANDS:
            alias = state["command_name"]
            state["command_name"] = _SCORE_ALIASES.get(alias, alias)
            _apply_list_range(state)
        explicit = command in _MAP_QUERIES and (state["target"] or state.get("set_id") or state.get("score_id"))
        with score_map_query(event) if explicit else nullcontext() as request:
            if request:
                try:
                    await _select_map(state, request)
                except (NetworkError, ValueError) as error:
                    state["error"] = str(error)
            if "score_id" not in state and "error" not in state:
                official = await find_binding("osu", qq, session_factory=get_session)
                _set_binding(state, official)
                await _resolve_player(state, name, selector, player_id, qq, official)
                _resolve_mode(state)
            yield

    return Depends(dependency)
