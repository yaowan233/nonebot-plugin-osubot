import asyncio
from itertools import count
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass

from expiringdict import ExpiringDict
from nonebot.internal.adapter import Event
from nonebot.typing import T_State

from ..api import osu_api
from ..utils import extract_beatmap_id, extract_beatmapset_id

try:
    from nonebot.adapters.onebot.v11 import GroupMessageEvent, GroupUploadNoticeEvent

    _ONEBOT_GROUP_EVENTS = (GroupMessageEvent, GroupUploadNoticeEvent)
except ImportError:
    _ONEBOT_GROUP_EVENTS = ()


@dataclass(slots=True)
class BeatmapContext:
    map_id: str | None = None
    set_id: str | None = None

    async def resolve_set_id(self) -> str | None:
        if not self.set_id and self.map_id:
            data = await osu_api("map", map_id=int(self.map_id))
            # Update only this snapshot, even if the group has moved to a different map.
            self.set_id = str(data["beatmapset_id"])
        return self.set_id


_contexts: ExpiringDict = ExpiringDict(max_len=10000, max_age_seconds=30 * 60)
_match_ids: ExpiringDict = ExpiringDict(max_len=10000, max_age_seconds=30 * 60)
_rating_ids: ExpiringDict = ExpiringDict(max_len=10000, max_age_seconds=30 * 60)
_match_order = count()
_pending_matches: dict[str, dict[int, str]] = {}


def onebot_group_key(event: Event) -> str | None:
    """OneBot accounts can take turns receiving messages and uploads in the same QQ group."""
    if isinstance(event, _ONEBOT_GROUP_EVENTS):
        return f"onebot.v11:group:{event.group_id}"
    return None


def _context_key(event: Event) -> str:
    if key := onebot_group_key(event):
        return key
    adapter_scope = f"{event.__class__.__module__}:{getattr(event, 'self_id', '')}"
    group_id = getattr(event, "group_id", None) or getattr(event, "group_openid", None)
    if group_id is not None:
        return f"{adapter_scope}:group:{group_id}"
    if channel_id := getattr(event, "channel_id", None):
        guild_id = getattr(event, "guild_id", None)
        return f"{adapter_scope}:channel:{guild_id}:{channel_id}"
    return f"{adapter_scope}:private:{event.get_session_id()}"


def _selection(key: str, map_id: int | str | None, set_id: int | str | None) -> BeatmapContext:
    """Keep a known pairing only when refreshing the same map or set."""
    bid = str(map_id) if map_id is not None else None
    sid = str(set_id) if set_id is not None else None
    previous = _contexts.get(key)
    if previous:
        if bid and not sid and bid == previous.map_id:
            sid = previous.set_id
        elif sid and not bid and sid == previous.set_id:
            bid = previous.map_id
    return BeatmapContext(bid, sid)


class PendingScoreMap:
    """One candidate for the group's next map. A list has no single selection."""

    def __init__(self, key: str):
        self.key = key
        self.ready: asyncio.Future[BeatmapContext | None] = asyncio.get_running_loop().create_future()

    def select(self, map_id: int | str | None, set_id: int | str | None = None) -> None:
        if self.ready.done():
            return
        if map_id is None and set_id is None:
            # A multi-score list leaves the preceding choice in effect.
            self.close(None)
        else:
            self.ready.set_result(_selection(self.key, map_id, set_id))

    def close(self, result: BeatmapContext | None) -> None:
        pending = _pending.get(self.key)
        if pending and self in pending:
            pending.remove(self)
            if not pending:
                del _pending[self.key]
        if not self.ready.done():
            self.ready.set_result(result)


_pending: dict[str, list[PendingScoreMap]] = {}


@contextmanager
def score_map_query(event: Event):
    key = _context_key(event)
    request = PendingScoreMap(key)
    _pending.setdefault(key, []).append(request)
    try:
        yield request
    finally:
        # A failed query has no result for its waiters. Keep the last successful map.
        request.close(BeatmapContext())


@contextmanager
def map_selection(event: Event, map_id: int | str | None = None, set_id: int | str | None = None):
    """Expose explicit IDs immediately and persist them only if the operation succeeds."""
    if map_id is None and set_id is None:
        yield None
        return
    with score_map_query(event) as request:
        context = _selection(request.key, map_id, set_id)
        request.ready.set_result(context)
        yield context
        _store_context(request.key, context, request)


@asynccontextmanager
async def set_selection(event: Event, raw: str):
    """A download or conversion uses the set but a difficulty link also selects that map."""
    if not raw:
        yield await get_last_set_id(event)
        return
    bid = extract_beatmap_id(raw)
    sid = extract_beatmapset_id(raw) or (raw if raw.isdigit() else None)
    with map_selection(event, bid, sid) as selection:
        yield await selection.resolve_set_id() if selection else None


async def track_score_map(event: Event, state: T_State):
    """Register before player resolution, including commands that can return a single row."""
    with score_map_query(event) as request:
        state["score_map_request"] = request
        yield


async def resolve_map_context(event: Event) -> BeatmapContext:
    """Use the most recent selection, without waiting for its image to render."""
    key = _context_key(event)
    while pending := _pending.get(key):
        context = await asyncio.shield(pending[-1].ready)
        if context is not None:
            return context
    return _contexts.get(key) or BeatmapContext()


async def resolve_map_id(event: Event) -> str | None:
    return (await resolve_map_context(event)).map_id


def _store_context(key: str, context: BeatmapContext, request: PendingScoreMap | None = None) -> None:
    pending = _pending.get(key, [])
    if request is not None:
        if request not in pending:
            return  # A more recent successful selection already superseded this card.
        pending = pending[: pending.index(request) + 1]
    _contexts[key] = context
    for prior in pending.copy():
        prior.close(context)


def remember_map(
    event: Event, map_id: int | str, set_id: int | str | None = None, *, request: PendingScoreMap | None = None
) -> None:
    """Remember a beatmap, preserving its known set id when refreshing the same map."""
    key = _context_key(event)
    _store_context(key, _selection(key, map_id, set_id), request)


def remember_set(event: Event, set_id: int | str, *, request: PendingScoreMap | None = None) -> None:
    """Remember a beatmapset, preserving its known map id when refreshing the same set."""
    key = _context_key(event)
    _store_context(key, _selection(key, None, set_id), request)


def get_last_map_id(event: Event) -> str | None:
    context = _contexts.get(_context_key(event))
    return context.map_id if context else None


def remember_match(event: Event, match_id: str, *, order: int | None = None) -> None:
    """Classic matches update both histories. Lazer rooms only update ratings."""
    key = _context_key(event)
    if order is None:
        order = next(_match_order)
    if order > _rating_ids.get(key, (-1, None))[0]:
        _rating_ids[key] = (order, match_id)
    if match_id.isdecimal() and order > _match_ids.get(key, (-1, None))[0]:
        _match_ids[key] = (order, match_id)


@contextmanager
def match_query(event: Event, match_id: str):
    key = _context_key(event)
    order = next(_match_order)
    pending = _pending_matches.setdefault(key, {})
    pending[order] = match_id
    try:
        yield
        remember_match(event, match_id, order=order)
    finally:
        del pending[order]
        if not pending:
            _pending_matches.pop(key, None)


def _latest_match(event: Event, *, classic: bool) -> str | None:
    key = _context_key(event)
    saved = (_match_ids if classic else _rating_ids).get(key, (-1, None))
    for order, match_id in reversed(_pending_matches.get(key, {}).items()):
        if order <= saved[0]:
            break
        if not classic or match_id.isdecimal():
            return match_id
    return saved[1]


def get_last_rating_id(event: Event) -> str | None:
    return _latest_match(event, classic=False)


def get_last_match_id(event: Event) -> str | None:
    return _latest_match(event, classic=True)


async def get_last_set_id(event: Event) -> str | None:
    context = await resolve_map_context(event)
    return await context.resolve_set_id()


def clear_contexts() -> None:
    """Clear cached contexts; intended for tests."""
    for pending in list(_pending.values()):
        for request in pending.copy():
            request.close(BeatmapContext())
    _contexts.clear()
    _pending_matches.clear()
    _match_ids.clear()
    _rating_ids.clear()
