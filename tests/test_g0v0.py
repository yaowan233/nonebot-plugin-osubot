from unittest.mock import AsyncMock

import pytest


def _g0v0_score_payload() -> dict:
    return {
        "accuracy": 0.9876,
        "beatmap_id": 2553242,
        "best_id": 1,
        "build_id": None,
        "ended_at": "2026-08-28T12:00:00Z",
        "has_replay": False,
        "id": 123,
        "is_perfect_combo": False,
        "legacy_perfect": False,
        "max_combo": 500,
        "maximum_statistics": {"great": 1000, "miss": 1},
        "mods": [{"acronym": "RX"}],
        "passed": True,
        "pp": 321.45,
        "preserve": True,
        "rank": "A",
        "ranked": True,
        "ruleset_id": 0,
        "started_at": "2026-08-28T11:57:00Z",
        "statistics": {"great": 1000, "miss": 1},
        "total_score": 1_000_000,
        "type": "solo_score",
        "user_id": 408,
    }


def _official_map_payload() -> dict:
    return {
        "id": 2553242,
        "beatmapset_id": 123456,
        "version": "Insane",
        "total_length": 180,
        "mode": "osu",
        "mode_int": 0,
        "bpm": 200,
        "cs": 4,
        "accuracy": 8,
        "ar": 9,
        "drain": 6,
        "difficulty_rating": 5.67,
        "checksum": "0123456789abcdef0123456789abcdef",
        "user_id": 42,
        "convert": False,
        "status": "ranked",
        "is_scoreable": True,
        "max_combo": 600,
        "count_circles": 500,
        "count_sliders": 400,
        "count_spinners": 2,
        "beatmapset": {"id": 123456, "artist": "artist", "title": "title", "creator": "mapper"},
    }


@pytest.mark.asyncio
async def test_g0v0_map_scores_uses_ruleset_and_fallback_map(monkeypatch):
    from nonebot_plugin_osubot import api

    request = AsyncMock(return_value=[_g0v0_score_payload()])
    monkeypatch.setattr(api, "g0v0_make_request", request)

    scores = await api.g0v0_map_scores(2553242, 408, "rxosu", _official_map_payload())

    called_url = request.await_args.args[0]
    assert "ruleset=osurx" in called_url
    assert "mode=" not in called_url
    assert len(scores) == 1
    assert scores[0].beatmap.set_id == 123456
    assert scores[0].beatmap.artist == "artist"
    assert scores[0].beatmap.title == "title"
    assert scores[0].beatmap.stars == 5.67


@pytest.mark.asyncio
async def test_g0v0_headers_stay_anonymous_after_token_failure(monkeypatch):
    from nonebot_plugin_osubot import api

    api.g0v0_token_cache.clear()
    monkeypatch.setattr(api, "_g0v0_token_failed", True)

    assert await api.g0v0_headers() == {"x-api-version": "20220705"}


def test_searchable_fields_survive_map_score_conversion():
    from nonebot_plugin_osubot.api import _g0v0_scores_to_unified
    from nonebot_plugin_osubot.score_query import map_score_to_unified
    from nonebot_plugin_osubot.schema import NewScore
    from nonebot_plugin_osubot.draw.utils import filter_scores_with_regex
    from nonebot_plugin_osubot.matcher.utils import parse_bp_filter_text

    data = _official_map_payload()
    data["beatmapset"].update(source="Touhou", title_unicode="歌曲", aliases=["Nickname"])
    data["owners"] = [{"id": 24, "username": "Guest Mapper"}]
    raw = _g0v0_score_payload()
    raw.update(has_replay=True, ruleset_id=3, statistics={"perfect": 900, "great": 300})
    mania = NewScore(**raw)
    raw.update(
        ruleset_id=2,
        legacy_score_id=42,
        maximum_statistics={"great": 500, "large_tick_hit": 200, "small_tick_hit": 100},
        statistics={"great": 498, "miss": 5, "large_tick_miss": 3, "small_tick_miss": 7},
    )
    catch = NewScore(**raw)
    for convert in (map_score_to_unified, lambda score, metadata: _g0v0_scores_to_unified([score], metadata)[0]):
        scores = [convert(item, data) for item in (mania, catch)]

        def search(text):
            conditions, rest = parse_bp_filter_text(text)
            assert not rest
            return [row.ruleset_id for row in filter_scores_with_regex(scores, conditions)]

        assert search("replay=true total=902 cb>=0.8 cb<0.9") == [3, 2]
        assert search("rate>=3 q<4 perfect>=0.9") == [3]
        assert search("mf=2 md=3 ml=7") == [2]
        assert search("host=mapper c=Guest guest=24") == [3, 2]
        assert search("host=Guest") == []
        assert search("t=歌曲 alias=nick source=touhou") == [3, 2]
        assert search("y=touhou status=ranked eid=123") == [3, 2]
