from io import BytesIO
import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest


def _score() -> SimpleNamespace:
    return SimpleNamespace(ended_at=datetime.now(), mods=[])


@pytest.mark.asyncio
async def test_tag_search_fetches_missing_sets_once_after_other_filters():
    import nonebot_plugin_osubot.draw.bp as bp

    scores = [_score() for _ in range(5)]
    for index, score in enumerate(scores):
        score.pp = 100 if index == 4 else 300
        score.beatmap = SimpleNamespace(set_id=2 if index == 4 else 1, tags=None)
        score.beatmapset = None
    scores[2].beatmap.tags = "english"
    scores[3].beatmapset = SimpleNamespace(tags="anime")
    fetch = AsyncMock(return_value=SimpleNamespace(tags="japanese anime"))
    with (
        patch.object(bp, "get_user_scores", new=AsyncMock(return_value=scores)),
        patch.object(bp, "get_beatmapsets_info", new=fetch),
        patch.object(bp, "cal_score_info", side_effect=lambda _lazer, score, _source: score),
    ):
        _, selected = await bp.select_bp_scores(
            "bp", 1, True, "osu", [], 1, 200, 0, [("tag", "=", "anime"), ("pp", ">=", "300")], "osu"
        )
    assert selected == [scores[0], scores[1], scores[3]]
    fetch.assert_awaited_once_with(1)


@pytest.mark.asyncio
async def test_tag_fetch_failure_is_reported():
    import nonebot_plugin_osubot.draw.bp as bp
    from nonebot_plugin_osubot.exceptions import NetworkError

    score = _score()
    score.beatmap = SimpleNamespace(set_id=1, tags=None)
    with patch.object(bp, "get_beatmapsets_info", new=AsyncMock(side_effect=NetworkError("标签获取失败"))):
        with pytest.raises(NetworkError, match="标签获取失败"):
            await bp._ensure_score_tags([score])


@pytest.mark.asyncio
async def test_plain_bp_range_only_requests_needed_api_rows():
    import nonebot_plugin_osubot.draw.bp as bp

    scores = [_score() for _ in range(20)]
    get_scores = AsyncMock(return_value=scores)
    with (
        patch.object(bp, "get_user_scores", new=get_scores),
        patch.object(bp, "cal_score_info", side_effect=lambda _is_lazer, score, _source: score),
    ):
        _all_scores, selected = await bp.select_bp_scores("bp", 1, True, "osu", [], 1, 20, 0, [], "osu")

    assert selected == scores
    assert get_scores.await_args.kwargs["limit"] == 20


@pytest.mark.asyncio
async def test_first_place_scores_use_official_firsts_scope():
    import nonebot_plugin_osubot.draw.bp as bp

    scores = [_score() for _ in range(20)]
    get_scores = AsyncMock(return_value=scores)
    with (
        patch.object(bp, "get_user_scores", new=get_scores),
        patch.object(bp, "cal_score_info", side_effect=lambda _is_lazer, score, _source: score),
    ):
        _all_scores, selected = await bp.select_bp_scores("firsts", 1, True, "osu", [], 1, 20, 0, [], "osu")

    assert selected == scores
    assert get_scores.await_args.args[2] == "firsts"
    assert get_scores.await_args.kwargs["limit"] == 20


@pytest.mark.asyncio
async def test_filtered_bp_still_requests_full_search_window():
    import nonebot_plugin_osubot.draw.bp as bp

    scores = [_score()]
    get_scores = AsyncMock(return_value=scores)
    with (
        patch.object(bp, "get_user_scores", new=get_scores),
        patch.object(bp, "cal_score_info", side_effect=lambda _is_lazer, score, _source: score),
        patch.object(bp, "filter_scores_with_regex", return_value=scores),
    ):
        await bp.select_bp_scores("bp", 1, True, "osu", [], 1, 20, 0, [("title", "~", "map")], "osu")

    assert get_scores.await_args.kwargs["limit"] == 200


@pytest.mark.asyncio
async def test_draw_bp_fetches_user_and_scores_concurrently():
    import nonebot_plugin_osubot.draw.bp as bp

    info_started = asyncio.Event()
    info = object()

    async def get_info(*_args, **_kwargs):
        info_started.set()
        return info

    async def select(*_args, **_kwargs):
        await asyncio.wait_for(info_started.wait(), timeout=1)
        score = _score()
        return [score], [score]

    with (
        patch.object(bp, "get_user_info_data", side_effect=get_info),
        patch.object(bp, "select_bp_scores", side_effect=select),
        patch.object(bp, "draw_pfm", new=AsyncMock(return_value=BytesIO(b"image"))) as draw,
    ):
        result = await bp.draw_bp("bp", 1, True, "osu", [], 1, 20, 0, [], "osu")

    assert result.getvalue() == b"image"
    assert draw.await_args.kwargs["info"] is info


@pytest.mark.asyncio
async def test_bp_list_keeps_official_api_pp_while_calculating_modded_stars(tmp_path):
    import nonebot_plugin_osubot.draw.bp as bp

    beatmap = SimpleNamespace(
        id=456,
        set_id=123,
        checksum=None,
        stars=5.0,
        title="Map",
        artist="Artist",
        version="Insane",
    )
    score = SimpleNamespace(
        beatmap=beatmap,
        beatmapset=None,
        pp=321.45,
        rank="SH",
        max_combo=1793,
        accuracy=99.0,
        mods=[SimpleNamespace(acronym="DT", settings=None)],
        ended_at=SimpleNamespace(strftime=lambda _format: "2026.01.01"),
        score_version="lazer",
    )
    statistics = SimpleNamespace(model_dump=lambda: {"global_rank": 1, "pp": 1000})
    info = SimpleNamespace(
        id=1,
        username="player",
        country_code="CN",
        support_level=0,
        team=None,
        statistics=statistics,
    )
    osu_file = tmp_path / "123" / "456.osu"
    osu_file.parent.mkdir()
    osu_file.write_text("osu file", encoding="utf-8")

    with (
        patch.object(bp, "map_path", tmp_path),
        patch.object(bp, "get_user_info_data", new=AsyncMock(return_value=info)),
        patch.object(bp, "get_pfm_img", new=AsyncMock()),
        patch.object(bp, "ensure_osu_file", new=AsyncMock(return_value=osu_file)),
        patch.object(bp, "_player_avatar_data_uri", new=AsyncMock(return_value=None)),
        patch.object(bp, "_team_icon_data", new=AsyncMock(return_value=None)),
        patch.object(bp, "cal_stars", return_value=8.76),
        patch.object(bp, "render_bp_svg", new=AsyncMock(return_value=BytesIO(b"image"))) as render,
    ):
        result = await bp.draw_pfm("bp", 1, [score], [score], "osu", "osu", 1, 1, 0)

    play = render.await_args.args[0]["plays"][0]
    assert result.getvalue() == b"image"
    assert play["pp"] == 321.45
    assert play["stars"] == 8.76
    assert play["rank"] == "SH"
    assert play["combo"] == 1793


@pytest.mark.asyncio
async def test_bp_list_falls_back_to_api_values_when_osu_download_fails(tmp_path):
    """One unavailable optional .osu file must not abort the whole BP image."""
    import nonebot_plugin_osubot.draw.bp as bp

    beatmap = SimpleNamespace(
        id=456,
        set_id=123,
        checksum="checksum",
        stars=5.0,
        title="Map",
        artist="Artist",
        version="Insane",
    )
    score = SimpleNamespace(
        beatmap=beatmap,
        beatmapset=None,
        pp=321.45,
        accuracy=99.0,
        mods=[SimpleNamespace(acronym="DT", settings=None)],
        ended_at=SimpleNamespace(strftime=lambda _format: "2026.01.01"),
        score_version="lazer",
    )
    info = SimpleNamespace(
        id=1,
        username="player",
        country_code="CN",
        support_level=0,
        team=None,
        statistics=SimpleNamespace(model_dump=lambda: {"global_rank": 1, "pp": 1000}),
    )

    with (
        patch.object(bp, "map_path", tmp_path),
        patch.object(bp, "get_pfm_img", new=AsyncMock(side_effect=TimeoutError("cover timed out"))),
        patch.object(bp, "ensure_osu_file", new=AsyncMock(side_effect=Exception("download failed"))),
        patch.object(bp, "_player_avatar_data_uri", new=AsyncMock(return_value=None)),
        patch.object(bp, "_team_icon_data", new=AsyncMock(return_value=None)),
        patch.object(bp, "render_bp_svg", new=AsyncMock(return_value=BytesIO(b"image"))) as render,
    ):
        result = await bp.draw_pfm("bp", 1, [score], [score], "osu", "osu", 1, 1, 0, info=info)

    assert result.getvalue() == b"image"
    play = render.await_args.args[0]["plays"][0]
    assert play["pp"] == 321.45
    assert play["stars"] == 5.0


@pytest.mark.asyncio
async def test_draw_pfm_rejects_an_empty_score_list():
    import nonebot_plugin_osubot.draw.bp as bp
    from nonebot_plugin_osubot.exceptions import NetworkError

    with pytest.raises(NetworkError, match="未查询到游玩记录"):
        await bp.draw_pfm("prlist", 1, [], [], "osu", "osu")


def test_bp_list_only_requires_osu_files_for_local_calculation():
    from nonebot_plugin_osubot.draw.bp import _requires_osu_file

    def score(pp, acronym):
        return SimpleNamespace(pp=pp, mods=[SimpleNamespace(acronym=acronym)])

    assert not _requires_osu_file(score(321.45, "HD"))
    assert not _requires_osu_file(score(321.45, "CL"))
    assert _requires_osu_file(score(321.45, "DT"))
    assert _requires_osu_file(score(321.45, "DA"))
    assert _requires_osu_file(score(None, "HD"))


def test_bp_list_caches_locally_calculated_pp(tmp_path):
    import nonebot_plugin_osubot.draw.bp as bp

    osu_file = tmp_path / "map.osu"
    osu_file.write_text("osu file", encoding="utf-8")
    score = SimpleNamespace(
        ruleset_id=0,
        mods=[],
        accuracy=99.0,
        max_combo=100,
        legacy_total_score=1_000_000,
        statistics=SimpleNamespace(model_dump=lambda **_: {"great": 100}),
    )
    bp._calculated_pp_cache.clear()
    with patch.object(bp, "cal_pp", return_value=SimpleNamespace(pp=456.78)) as cal_pp:
        assert bp._calculated_pp(score, osu_file, "osu") == 456.78
        assert bp._calculated_pp(score, osu_file, "osu") == 456.78

    cal_pp.assert_called_once()
    bp._calculated_pp_cache.clear()


@pytest.mark.asyncio
async def test_first_place_list_uses_distinct_heading(tmp_path):
    import nonebot_plugin_osubot.draw.bp as bp

    beatmap = SimpleNamespace(
        id=456,
        set_id=123,
        checksum=None,
        stars=5.0,
        title="Map",
        artist="Artist",
        version="Insane",
    )
    score = SimpleNamespace(
        beatmap=beatmap,
        pp=None,
        accuracy=99.0,
        mods=[],
        ended_at=SimpleNamespace(strftime=lambda _format: "2026.01.01"),
        score_version="lazer",
    )
    statistics = SimpleNamespace(model_dump=lambda: {"global_rank": 1})
    info = SimpleNamespace(
        id=1,
        username="player",
        country_code="CN",
        support_level=0,
        team=None,
        statistics=statistics,
    )
    osu_file = tmp_path / "123" / "456.osu"
    osu_file.parent.mkdir()
    osu_file.write_text("osu file", encoding="utf-8")

    with (
        patch.object(bp, "map_path", tmp_path),
        patch.object(bp, "get_pfm_img", new=AsyncMock()),
        patch.object(bp, "ensure_osu_file", new=AsyncMock(return_value=osu_file)),
        patch.object(bp, "_player_avatar_data_uri", new=AsyncMock(return_value=None)),
        patch.object(bp, "_team_icon_data", new=AsyncMock(return_value=None)),
        patch.object(bp, "cal_stars", return_value=5.0),
        patch.object(bp, "cal_pp", return_value=SimpleNamespace(pp=456.78)) as cal_pp,
        patch.object(bp, "render_bp_svg", new=AsyncMock(return_value=BytesIO(b"image"))) as render,
    ):
        result = await bp.draw_pfm("firsts", 1, [score], [score], "osu", "osu", 1, 1, info=info)

    payload = render.await_args.args[0]
    assert result.getvalue() == b"image"
    assert payload["section_title"] == "第一名成绩"
    assert payload["range_label"] == "榜一 1–1"
    assert payload["plays"][0]["pp"] == 456.78
    cal_pp.assert_called_once()


@pytest.mark.asyncio
async def test_extended_search_enriches_only_remaining_sets_and_uses_difficulty_owners(monkeypatch):
    from nonebot_plugin_osubot import api
    from nonebot_plugin_osubot.draw import bp
    from nonebot_plugin_osubot.matcher.utils import parse_bp_filter_text
    from nonebot_plugin_osubot.schema.score import UnifiedBeatmap
    from test_bp_filters import make_score

    def play(bid, sid, pp):
        return make_score(
            pp=pp,
            beatmap=UnifiedBeatmap(
                id=bid,
                set_id=sid,
                title="Song",
                artist="Composer",
                version="Insane",
                creator="Host",
                total_length=240,
                mode=0,
            ),
        )

    scores = [play(1, 99, 100), play(2, 42, 300), play(3, 42, 400)]
    details = SimpleNamespace(
        genre_id=3,
        language_id=3,
        source="TV",
        tags="anime",
        user_id=65,
        beatmaps=[
            SimpleNamespace(id=i, max_combo=900, owners=[SimpleNamespace(id=i, username=name)])
            for i, name in [(2, "Host"), (3, "Guest")]
        ],
    )
    fetch = AsyncMock(return_value=details)
    monkeypatch.setattr(bp, "get_beatmapsets_info", fetch)
    monkeypatch.setattr(api.plugin_config, "osu_beatmap_aliases", {42: ["Example"]})
    filters, rest = parse_bp_filter_text("g=anime language=japanese cb>=0.95 pp>=200 guest=Guest alias=example")
    assert not rest
    assert await bp.filter_bp_scores(scores, filters) == [scores[2]]
    fetch.assert_awaited_once_with(42)
    filters, _ = parse_bp_filter_text("genre=动漫 l=日语 c=Guest title=Example")
    assert await bp.filter_bp_scores(scores[1:], filters) == [scores[2]]
    fetch.assert_awaited_once_with(42)


@pytest.mark.asyncio
async def test_search_uses_mod_adjusted_attributes_and_preserves_original_ranks(tmp_path, monkeypatch):
    from nonebot_plugin_osubot.draw import bp
    from nonebot_plugin_osubot.matcher.utils import parse_bp_filter_text
    from nonebot_plugin_osubot.schema.score import Mod, UnifiedBeatmap
    from test_bp_filters import make_score

    beatmap = UnifiedBeatmap(
        id=1,
        set_id=42,
        title="Song",
        artist="Artist",
        version="Insane",
        creator="Host",
        total_length=240,
        mode=0,
        bpm=180,
        stars=5.2,
        ar=9,
        od=8,
        hp=6,
        cs=4,
    )
    rows = [
        make_score(beatmap=beatmap, ruleset_id=0, pp=200, mods=[]),
        make_score(beatmap=beatmap, ruleset_id=0, pp=310, mods=[Mod(acronym="DT")]),
        make_score(beatmap=beatmap, ruleset_id=0, pp=None, mods=[Mod(acronym="DT")]),
    ]
    path = tmp_path / "1.osu"
    path.touch()
    ensure = AsyncMock(return_value=path)
    monkeypatch.setattr(bp, "ensure_osu_file", ensure)
    monkeypatch.setattr(bp, "cal_stars", lambda row, path, source: 6.87)
    monkeypatch.setattr(bp, "cal_pp", lambda row, path, source: SimpleNamespace(pp=315))
    query, rest = parse_bp_filter_text("bpm=270 length<3:00 ar>=10 od>=9")
    assert not rest
    assert await bp.filter_bp_scores(rows, query) == rows[1:]
    ensure.assert_not_awaited()
    query, _ = parse_bp_filter_text("pp>=300 r>=6.5")
    assert await bp.filter_bp_scores(rows, query) == rows[1:]
    ensure.assert_awaited_once_with(42, 1, None)
    assert rows[2].pp == 315
    assert beatmap.stars == 5.2
    assert beatmap.bpm == 180
    assert beatmap.total_length == 240


@pytest.mark.asyncio
async def test_bp_list_reuses_score_profile_but_refetches_scores(monkeypatch):
    from nonebot_plugin_osubot import api
    from nonebot_plugin_osubot.draw import bp

    monkeypatch.setattr(api, "_score_profiles", {})
    profile = AsyncMock(return_value=SimpleNamespace(id=12546))
    monkeypatch.setattr(api.get_server("osu"), "get_user", profile)
    monkeypatch.setattr(api, "save_user_info_snapshot", AsyncMock())
    scores = AsyncMock(return_value=[_score()])
    monkeypatch.setattr(bp, "get_user_scores", scores)
    monkeypatch.setattr(bp, "cal_score_info", lambda _, row, __: row)
    monkeypatch.setattr(bp, "draw_pfm", AsyncMock(return_value=BytesIO(b"image")))

    for _ in range(2):
        await bp.draw_bp("bp", 12546, True, "osu", [], 1, 5, 0, [], "osu")
    assert scores.await_count == 2
    assert profile.await_count == 1


@pytest.mark.asyncio
async def test_optional_file_wait_does_not_block_the_whole_list(monkeypatch):
    import nonebot_plugin_osubot.draw.bp as bp

    stopped = asyncio.Event()

    async def slow():
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    monkeypatch.setattr(bp, "_LIST_ASSET_TIMEOUT", 0.01, raising=False)
    await asyncio.wait_for(bp._gather_optional_assets([slow()], batch_size=5, label="谱面文件"), 1)
    assert stopped.is_set()


@pytest.mark.asyncio
async def test_list_calculates_each_ready_map_once_per_play_while_others_download(tmp_path, monkeypatch):
    from test_bp_filters import make_score
    from nonebot_plugin_osubot.draw import bp
    from nonebot_plugin_osubot.schema.score import Mod

    rows = [make_score(mods=[Mod(acronym=m)]) for m in ("DT", "HR", "EZ")]
    rows[1].pp = None
    for row in rows:
        row.beatmap.checksum = "current"
    rows[-1].beatmap.id = 124
    started = asyncio.Event()
    loop = asyncio.get_running_loop()
    downloads = []

    async def ensure(sid, bid, checksum):
        downloads.append((sid, bid, checksum))
        if bid == 124:
            await started.wait()
        path = tmp_path / str(sid) / f"{bid}.osu"
        path.parent.mkdir(exist_ok=True)
        path.touch()
        return path

    def stars(row, path, source):
        if row.beatmap.id == 123:
            loop.call_soon_threadsafe(started.set)
        return {"DT": 8.5, "HR": 7.9, "EZ": 5.1}[row.mods[0].acronym]

    cover = AsyncMock()

    def pp(*args):
        return SimpleNamespace(pp=123.45)

    render = AsyncMock(return_value=BytesIO(b"list"))
    info = SimpleNamespace(id=1, username="x", country_code="CN", support_level=0, team=None, statistics=None)
    monkeypatch.setattr(bp, "map_path", tmp_path)
    monkeypatch.setattr(bp, "get_pfm_img", cover)
    monkeypatch.setattr(bp, "ensure_osu_file", ensure)
    monkeypatch.setattr(bp, "_player_avatar_data_uri", AsyncMock(return_value=None))
    monkeypatch.setattr(bp, "_team_icon_data", AsyncMock(return_value=None))
    monkeypatch.setattr(bp, "_banner", AsyncMock(return_value=None))
    monkeypatch.setattr(bp, "cal_stars", stars)
    monkeypatch.setattr(bp, "cal_pp", pp)
    monkeypatch.setattr(bp, "render_bp_svg", render)
    monkeypatch.setattr(bp, "_LIST_ASSET_TIMEOUT", 0.5)
    await bp.draw_pfm("bp", 1, rows, rows, "osu", "osu", 1, 3, info=info)
    plays = render.await_args.args[0]["plays"]
    assert [p["stars"] for p in plays] == [8.5, 7.9, 5.1]
    assert [p["pp"] for p in plays] == [321.5, 123.45, 321.5]
    assert [p["index"] for p in plays] == [1, 2, 3]
    assert rows[1].pp is None
    assert sorted(downloads) == [(456, 123, "current"), (456, 124, "current")]
    cover.assert_awaited_once()


@pytest.mark.asyncio
async def test_tbp_interval_skips_last_day():
    from datetime import timedelta, timezone
    import nonebot_plugin_osubot.draw.bp as bp

    now = datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)
    scores = [SimpleNamespace(ended_at=now - timedelta(hours=h), mods=[]) for h in (8, 25, 165, 175)]
    with (
        patch.object(bp, "get_user_scores", new=AsyncMock(return_value=scores)),
        patch.object(bp, "cal_score_info", side_effect=lambda _, score, source: score),
    ):
        _, result = await bp.select_bp_scores("tbp", 1, True, "osu", [], 1, 200, 7, [], "osu", exclude_days=1)
    assert result == scores[1:3]
