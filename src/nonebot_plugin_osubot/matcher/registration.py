from typing import Annotated, Literal, cast

from arclet.alconna import AllParam
from nonebot import get_driver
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

with namespace("osubot") as command_namespace:
    command_namespace.disable_builtin_options = {"help", "shortcut", "completion"}


async def _first_word(event: Event) -> str:
    message = event.get_message()
    if not message or not message[0].is_text():
        return ""
    end = 1
    while end < len(message) and message[end].is_text():
        end += 1
    text = message[:end].extract_plain_text().lstrip()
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
    heads = {prefix + cmd: cmd for prefix in get_driver().config.command_start for cmd in names}

    async def literal_head(word: FirstWord, state: T_State) -> bool:
        if word not in heads:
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
