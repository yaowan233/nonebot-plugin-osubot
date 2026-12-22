import re
from typing import Annotated, Literal, cast

from arclet.alconna import AllParam
from nonebot import get_driver, get_plugin_config
from nonebot.adapters import Bot, Event
from nonebot.params import Depends
from nonebot.rule import Rule
from nonebot.typing import T_RuleChecker, T_State
from nonebot_plugin_alconna import (
    Alconna,
    AlconnaMatcher,
    Args,
    CommandMeta,
    Extension,
    Text,
    UniMessage,
    UniMsg,
    namespace,
    on_alconna,
)

from ..config import Config
from ..api import get_server
from ..mods import COMPACT_MODS
from ..utils import mods2list, parse_mode

_disabled_commands = {cmd.lower().lstrip("/") for cmd in get_plugin_config(Config).osu_disabled_commands}
_COMPACT = re.compile(r"^(\d+(?:-\d+)?)|#\d+(?:-\d+)?|[:&]\w+|\+[\w,，]+")
_COMPACT_TRANSLATION = str.maketrans("：＆＃＋", ":&#+")
_SCORE_OR_MAP = {"bp", "pfm", "recent", "pr", "rl", "pl", "tbp", "first", "score", "scorelist", "map", "bpa", "info"}


def _compact_argument(name: str, tail: str) -> bool:
    if name == "convert" and tail.startswith("--"):
        return True
    token = tail.split(maxsplit=1)[0].translate(_COMPACT_TRANSLATION)
    offset = 0
    while offset < len(token):
        match = _COMPACT.match(token, offset)
        if not match:
            return False
        part = match[0]
        if name in _SCORE_OR_MAP:
            if part.startswith("+"):
                mods = mods2list(part[1:])
                if not mods or not COMPACT_MODS.issuperset(mods):
                    return False
            elif part.startswith(":") and parse_mode(part[1:], allow_special=True) is None:
                return False
            elif part.startswith("&"):
                try:
                    get_server(part[1:])
                except ValueError:
                    return False
        offset = match.end()
    return True


with namespace("osubot") as command_namespace:
    command_namespace.disable_builtin_options = {"help", "shortcut", "completion"}


async def _first_word(event: Event) -> str:
    message = event.get_message()
    if not message or not message[0].is_text():
        return ""
    end = 1
    while end < len(message) and message[end].is_text():
        end += 1
    leading = message if end == len(message) else message[:end]
    text = leading.extract_plain_text().lstrip()
    prefixes = get_driver().config.command_start
    prefix = max((p for p in prefixes if text.startswith(p)), key=len, default=None)
    if prefix is None:
        return ""
    # Keep the whole name (including Chinese aliases) so /bp never steals /bpa or /bp分析.
    for pos in range(len(prefix), len(text)):
        if not text[pos].isalpha():
            return text[:pos]
    # A mention directly after the name still needs a separating space.
    return text if end == len(message) else ""


FirstWord = Annotated[str, Depends(_first_word)]


class _CommandRule(Rule):
    """Reject unrelated command names before NoneBot starts the checker's task group."""

    def __init__(self, rule: Rule, heads: dict[str, str]):
        super().__init__(*rule.checkers)
        self.heads = heads

    async def __call__(self, bot: Bot, event: Event, state: T_State, stack=None, dependency_cache=None) -> bool:
        if await _first_word(event) not in self.heads:
            return False
        return await super().__call__(bot, event, state, stack, dependency_cache)


async def _command_args(msg: UniMsg, head: FirstWord) -> UniMessage:
    # Keep quoted filters, repeated spaces and mentions exactly as the user sent them.
    first = cast(Text, msg[0])
    tail = first.lstrip()[len(head) :].lstrip()
    return UniMessage(tail) + msg[1:]


CommandArgs = Annotated[UniMessage, Depends(_command_args)]


def osu_command(
    name: str, *, aliases: set[str] | None = None, takes_args: bool = True, rule: Rule | None = None, priority: int = 11
) -> type[AlconnaMatcher]:
    names = {name, *(aliases or ())}
    variants = {variant for cmd in names if cmd.isascii() for variant in (cmd.upper(), cmd.capitalize())}
    aliases = (names | variants) - {name}
    heads = {
        prefix + cmd: cmd if cmd in names else cmd.lower()
        for prefix in get_driver().config.command_start
        for cmd in names | variants
    }

    async def literal_head(word: FirstWord, state: T_State, event: Event) -> bool:
        if word not in heads or heads[word].lower() in _disabled_commands:
            return False
        text = event.get_message().extract_plain_text().lstrip()
        tail = text[len(word) :]
        if tail and not tail[0].isspace() and not _compact_argument(name, tail):
            return False
        state["canonical_command"] = name
        state["command_name"] = heads[word]
        return True

    args = Args["arguments?", AllParam] if takes_args else Args()
    matcher = on_alconna(
        Alconna(name, args, namespace="osubot", separators=" \t\r\n\u3000", meta=CommandMeta(compact=takes_args)),
        aliases=aliases,
        rule=Rule(literal_head),
        after_rule=rule,
        use_cmd_start=True,
        use_cmd_sep=False,
        use_origin=False,
        auto_send_output=False,
        priority=priority,
        block=True,
        _depth=1,
    )
    matcher.type = "message"
    matcher.rule = _CommandRule(matcher.rule, heads)
    return matcher


class _EventMessage(Extension):
    """Supply a parseable header after a passive event's own rule has accepted it."""

    id = "osubot.event"
    priority = 0

    def __init__(self, name: str, event_type: str):
        self.name = name
        self.event_type = event_type

    def validate(self, bot: Bot, event: Event) -> bool:
        return event.get_type() == self.event_type

    async def message_provider(self, event: Event, state: T_State, bot: Bot, use_origin: bool = False) -> UniMessage:
        return UniMessage.text(self.name)


def osu_event(
    name: str, event_type: Literal["message", "notice"], rule: Rule | T_RuleChecker, *, priority: int = 12
) -> type[AlconnaMatcher]:
    matcher = on_alconna(
        Alconna(name, namespace="osubot", meta=CommandMeta(hide=True)),
        rule=rule,
        extensions=[_EventMessage(name, event_type)],
        use_cmd_start=False,
        use_cmd_sep=False,
        priority=priority,
        block=True,
        _depth=1,
    )
    matcher.type = event_type
    return matcher
