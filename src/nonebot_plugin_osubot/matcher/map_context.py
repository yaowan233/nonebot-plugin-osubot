import asyncio
from contextlib import contextmanager
from dataclasses import dataclass

from expiringdict import ExpiringDict
from nonebot.internal.adapter import Event
from nonebot.typing import T_State

from ..api import osu_api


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


def _context_key(event: Event) -> str:
    adapter_scope = f"{event.__class__.__module__}:{getattr(event, 'self_id', '')}"
    group_id = getattr(event, "group_id", None) or getattr(event, "group_openid", None)
    if group_id is not None:
        return f"{adapter_scope}:group:{group_id}"
    if channel_id := getattr(event, "channel_id", None):
        guild_id = getattr(event, "guild_id", None)
        return f"{adapter_scope}:channel:{guild_id}:{channel_id}"
    return f"{adapter_scope}:private:{event.get_session_id()}"


class PendingScoreMap:
    """One candidate for the group's next map. A list has no single selection."""

    def __init__(self, key: str):
        self.key = key
        self.ready: asyncio.Future[BeatmapContext | None] = asyncio.get_running_loop().create_future()

    def select(self, map_id: int | str | None, set_id: int | str | None = None) -> None:
        if self.ready.done():
            return
        if map_id is None:
            # A multi-score list leaves the preceding choice in effect.
            self.close(None)
        else:
            self.ready.set_result(BeatmapContext(str(map_id), str(set_id) if set_id else None))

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


async def track_score_map(event: Event, state: T_State):
    """Register before player resolution, including commands that can return a single row."""
    with score_map_query(event) as request:
        state["score_map_request"] = request
        yield


async def track_explicit_map(event: Event, state: T_State):
    """Only explicit targets start a new selection. Implicit lookups must not wait on themselves."""
    if "error" in state or not (state.get("target") or state.get("score_id")):
        yield
        return
    with score_map_query(event) as request:
        state["score_map_request"] = request
        if state.get("target"):
            request.select(state["target"], state.get("set_id"))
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
    normalized_map_id = str(map_id)
    context = _contexts.get(key)
    preserved_set_id = context.set_id if context and context.map_id == normalized_map_id else None
    _store_context(
        key,
        BeatmapContext(
            map_id=normalized_map_id,
            set_id=str(set_id) if set_id is not None else preserved_set_id,
        ),
        request,
    )


def remember_set(event: Event, set_id: int | str) -> None:
    """Remember a beatmapset, preserving its known map id when refreshing the same set."""
    key = _context_key(event)
    normalized_set_id = str(set_id)
    context = _contexts.get(key)
    preserved_map_id = context.map_id if context and context.set_id == normalized_set_id else None
    _store_context(key, BeatmapContext(map_id=preserved_map_id, set_id=normalized_set_id))


def remember_map_and_set(event: Event, map_id: int | str, set_id: int | str) -> None:
    _store_context(_context_key(event), BeatmapContext(map_id=str(map_id), set_id=str(set_id)))


def get_last_map_id(event: Event) -> str | None:
    context = _contexts.get(_context_key(event))
    return context.map_id if context else None


def remember_match(event: Event, match_id: str) -> None:
    # /mp can only draw classic matches. Rating commands can resume either kind.
    key = _context_key(event)
    _rating_ids[key] = match_id
    if match_id.isdecimal():
        _match_ids[key] = match_id


def get_last_rating_id(event: Event) -> str | None:
    return _rating_ids.get(_context_key(event))


def get_last_match_id(event: Event) -> str | None:
    return _match_ids.get(_context_key(event))


async def get_last_set_id(event: Event) -> str | None:
    context = await resolve_map_context(event)
    return await context.resolve_set_id()


def clear_contexts() -> None:
    """Clear cached contexts; intended for tests."""
    for pending in list(_pending.values()):
        for request in pending.copy():
            request.close(BeatmapContext())
    _contexts.clear()
    _match_ids.clear()
    _rating_ids.clear()
