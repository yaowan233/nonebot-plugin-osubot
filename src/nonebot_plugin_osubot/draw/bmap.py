import asyncio
import base64
from io import BytesIO
from collections import Counter

from ..api import get_beatmapsets_info
from ..exceptions import NetworkError
from ..file import user_cache_path
from ..schema.beatmap import Gds
from ..schema.beatmapsets import BeatmapSets, BidData
from .map import (
    GENRE_NAMES,
    LANGUAGE_NAMES,
    _nominations_text,
    _rating_payload,
    _related_user_names,
    draw_map_info,
)
from .map_render import duration_text, remote_image_data_uri, beatmap_background_data_uri
from .map_svg import render_bmap_svg
from .svg_render import thumbnail_data_uri


RANKED_STATUS = {
    -2: "graveyard",
    -1: "wip",
    0: "pending",
    1: "ranked",
    2: "approved",
    3: "qualified",
    4: "loved",
}


async def _avatar_data_uri(user_id: int) -> str:
    cache_path = user_cache_path / str(user_id) / "mapper_avatar.jpg"
    try:
        legacy_path = cache_path.with_suffix(".png")
        existing_path = cache_path if cache_path.exists() else legacy_path if legacy_path.exists() else None
        if existing_path is not None:
            return await asyncio.to_thread(
                thumbnail_data_uri,
                existing_path,
                max_width=64,
                max_height=64,
                quality=84,
            )
        result = await asyncio.wait_for(remote_image_data_uri(f"https://a.ppy.sh/{user_id}"), timeout=8)
        if result.startswith("data:"):
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = cache_path.with_suffix(".tmp")
            temporary.write_bytes(base64.b64decode(result.split(",", 1)[1]))
            temporary.replace(cache_path)
            return await asyncio.to_thread(
                thumbnail_data_uri,
                cache_path,
                max_width=64,
                max_height=64,
                quality=84,
            )
        return ""
    except Exception:
        return ""


def _has_different_owners(owner_groups: list[list[Gds]]) -> bool:
    return len({tuple(sorted(owner.id for owner in owners)) for owners in owner_groups}) > 1


def _set_tags(beatmapset: BeatmapSets) -> list[str]:
    """Rank patterns by the votes on all difficulties in the set."""
    names = {
        tag["id"]: tag["name"].split("/", 1)[-1]
        for tag in beatmapset.related_tags or []
        if tag.get("name") and "id" in tag
    }
    totals: Counter[str] = Counter()
    for item in beatmapset.beatmaps:
        for vote in item.top_tag_ids or []:
            name = names.get(vote.get("tag_id"))
            if name and vote.get("count"):
                totals[name] += vote["count"]
    return [name for name, _ in totals.most_common(8)]


def _nomination_progress(beatmapset: BeatmapSets) -> tuple[int, int] | None:
    # Historical ranked maps can have nominators even when their current count has reset.
    if beatmapset.ranked not in (-1, 0, 3):
        return None
    summary = beatmapset.nominations_summary or {}
    quotas = summary.get("required_meta") or {}
    required = summary.get("required")
    if required is None and quotas.get("main_ruleset"):
        modes = {item.mode_int for item in beatmapset.beatmaps}
        required = quotas["main_ruleset"] + (len(modes) - 1) * (quotas.get("non_main_ruleset") or 0)
    current = summary.get("current")
    if current is None or not required:
        return None
    return current, required


def _difficulty_owners(item: BidData, host_id: int, usernames: dict[int, str]) -> list[Gds]:
    if item.owners:
        return item.owners
    user_id = item.user_id or host_id
    return [Gds(id=user_id, username=usernames.get(user_id) or f"UID {user_id}")]


async def draw_bmap_info(mapid: int) -> BytesIO:
    beatmapset = await get_beatmapsets_info(mapid)
    difficulties = sorted(beatmapset.beatmaps, key=lambda item: (item.mode_int, item.difficulty_rating))
    if not difficulties:
        raise NetworkError("谱面组中没有可展示的难度")
    if len(difficulties) == 1:
        return await draw_map_info(difficulties[0].id, [])

    details = beatmapset.model_dump(exclude={"beatmaps"})
    host_id = beatmapset.user_id
    names = _related_user_names(details)
    names.update({o.id: o.username for item in difficulties for o in item.owners or [] if o.username})
    names.setdefault(host_id, beatmapset.creator)
    owners = [_difficulty_owners(item, host_id, names) for item in difficulties]
    show_owners = _has_different_owners(owners) or {o.id for o in owners[0]} != {host_id}
    avatar_ids = {host_id}
    if show_owners:
        avatar_ids.update(o.id for group in owners for o in group[:3])
    user_ids = sorted(avatar_ids)
    cover, *avatars = await asyncio.gather(
        beatmap_background_data_uri(
            min(difficulties, key=lambda item: item.difficulty_rating).id,
            beatmapset.id,
            f"https://assets.ppy.sh/beatmaps/{beatmapset.id}/covers/cover@2x.jpg",
        ),
        *(_avatar_data_uri(user_id) for user_id in user_ids),
    )
    portraits = dict(zip(user_ids, avatars))
    rating, votes, distribution = _rating_payload(details)
    payload = {
        "set": {
            "id": beatmapset.id,
            "title": beatmapset.title,
            "title_unicode": beatmapset.title_unicode,
            "artist": beatmapset.artist,
            "artist_unicode": beatmapset.artist_unicode,
            "creator": names[host_id],
            "source": beatmapset.source,
            "genre": GENRE_NAMES.get(beatmapset.genre_id, "其他"),
            "language": LANGUAGE_NAMES.get(beatmapset.language_id, "其他"),
            "bpm": beatmapset.bpm,
            "status": RANKED_STATUS.get(beatmapset.ranked, str(beatmapset.ranked)),
            "ranked_date": (beatmapset.ranked_date or "")[:10].replace("-", "."),
            "last_updated": beatmapset.last_updated[:10].replace("-", "."),
            "favourites": beatmapset.favourite_count,
            "tags": beatmapset.tags,
            "community_tags": _set_tags(beatmapset),
            "rating": rating,
            "rating_votes": votes,
            "rating_distribution": distribution,
            "nominations": _nominations_text(details) if beatmapset.current_nominations else "",
            "nomination_progress": _nomination_progress(beatmapset),
            "hype": beatmapset.hype,
            "packs": beatmapset.pack_tags or [],
            "plays": beatmapset.play_count
            if beatmapset.play_count is not None
            else sum(d.playcount for d in difficulties),
            "passes": sum(item.passcount for item in difficulties),
            "cover": cover if cover and cover.startswith("data:") else "",
            "avatar": portraits[host_id],
            "duration": duration_text(max(item.total_length for item in difficulties)),
        },
        "show_difficulty_owners": show_owners,
        "difficulties": [
            {
                "id": item.id,
                "version": item.version,
                "mode": item.mode_int,
                "stars": item.difficulty_rating,
                "length": duration_text(item.total_length),
                "combo": item.max_combo,
                "cs": item.cs,
                "ar": item.ar,
                "od": item.accuracy,
                "hp": item.drain,
                "circles": item.count_circles,
                "sliders": item.count_sliders,
                "plays": item.playcount,
                "passes": item.passcount,
                "owners": [{"id": o.id, "username": o.username, "avatar": portraits.get(o.id)} for o in group]
                if show_owners
                else [],
            }
            for item, group in zip(difficulties, owners)
        ],
    }
    return await render_bmap_svg(payload)
