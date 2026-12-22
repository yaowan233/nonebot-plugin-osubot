from types import SimpleNamespace

import pytest


def _score(mode=0, passed=True, **stats):
    from nonebot_plugin_osubot.schema.score import UnifiedScore, NewStatistics

    return UnifiedScore(
        ruleset_id=mode,
        rank="A" if passed else "F",
        accuracy=92,
        total_score=90362,
        ended_at="2026-01-01T00:00:00",
        max_combo=17,
        statistics=NewStatistics(**stats),
        passed=passed,
        pp=200,
        mods=[{"acronym": "DT", "settings": {"speed_change": 1.25}}],
    )


@pytest.mark.parametrize(
    ("mode", "stats", "maximum", "expected"),
    [
        (0, {"great": 90, "ok": 6, "meh": 2, "miss": 2}, {"great": 100}, {"great": 92, "ok": 6, "meh": 2}),
        (1, {"great": 50, "ok": 5, "miss": 1}, {"great": 56}, {"great": 51, "ok": 5}),
        (
            2,
            {"great": 20, "small_tick_miss": 2, "miss": 3},
            {"great": 23, "small_tick_hit": 20},
            {"great": 23, "small_tick_hit": 18, "small_tick_miss": 2},
        ),
        (3, {"perfect": 15, "great": 5, "good": 1, "miss": 1}, {"perfect": 22}, {"perfect": 16, "great": 5, "good": 1}),
    ],
)
def test_score_pp_projections_keep_real_judgements(monkeypatch, mode, stats, maximum, expected):
    from nonebot_plugin_osubot import pp

    score = _score(mode, **stats)
    score.maximum_statistics = maximum
    before = score.model_dump()

    def batch(requests):
        ss, fc = requests
        assert ss["acc"] == 100
        assert fc["mods"] == score.mods == ss["mods"]
        assert fc["mode"] == ss["mode"] == mode
        assert fc["statistics"].get("miss", 0) == 0
        assert all(fc["statistics"][key] == value for key, value in expected.items())
        assert 0 < fc["acc"] < 100
        return [SimpleNamespace(pp=312.5), SimpleNamespace(pp=255.2)]

    monkeypatch.setattr(pp, "get_osu_calculator", lambda: SimpleNamespace(calculate_many=batch))
    assert pp.score_projections(score, "fake.osu", "osu", 100) == (255.2, 312.5)
    assert score.model_dump() == before


def test_failed_score_tracks_time_not_combo_and_invalidates_on_revision(tmp_path):
    from nonebot_plugin_osubot.draw.score_details import timeline

    path = tmp_path / "example.osu"
    path.write_text("[HitObjects]\n3,4,1000,1,0\n3,4,1200,1,0\n3,4,3000,1,0\n")
    row = _score(0, False, great=1, miss=1)
    row.max_combo = 1
    chart = timeline(path, row, "osu")
    assert sum(chart["density"]) == 3
    assert chart["fail_position"] == pytest.approx(0.1)
    path.write_text(path.read_text() + "3,4,5000,1,0\n")
    assert timeline(path, row, "osu")["fail_position"] == pytest.approx(0.05)
    row.passed = True
    assert timeline(path, row, "osu")["fail_position"] is None


def test_converted_score_has_no_invented_time_position(tmp_path):
    from nonebot_plugin_osubot.draw.score_details import timeline

    path = tmp_path / "example.osu"
    path.write_text("[HitObjects]\n3,4,1000,1,0\n3,4,1200,1,0\n3,4,3000,1,0\n")
    row = _score(3, False, perfect=1, great=1, miss=1)
    row.maximum_statistics = {"perfect": 10}
    chart = timeline(path, row, "osu")
    assert chart["fail_position"] is None
    assert chart["judged_fraction"] == pytest.approx(0.3)


@pytest.mark.parametrize(("mode", "labels"), [(0, "CS AR OD HP"), (1, "OD HP"), (2, "CS AR HP"), (3, "KEYS OD HP")])
def test_dimensions_use_play_mode_and_track_changes(mode, labels):
    from nonebot_plugin_osubot.draw.score_details import dimensions

    before = SimpleNamespace(cs=4, ar=8, accuracy=7, drain=5)
    after = SimpleNamespace(cs=4, ar=9.5, accuracy=8, drain=5)
    rows = dimensions(before, after, mode)
    assert [row["key"] for row in rows] == labels.split()
    assert rows[-1]["before"] == rows[-1]["after"] == 5
    if mode == 0:
        assert rows[1]["before"] == 8
        assert rows[1]["after"] == 9.5


@pytest.mark.parametrize(
    ("mod", "speed", "expected_ar", "expected_od"),
    [("DT", None, 400, 21.0), ("HT", None, 800, 42.0), ("NC", 1.25, 480, 25.2), ("DC", 0.9, 667, 35.0)],
)
def test_score_shows_mod_adjusted_timings_once(mod, speed, expected_ar, expected_od):
    from copy import copy

    from nonebot_plugin_osubot.beatmap_stats_moder import with_mods
    from nonebot_plugin_osubot.mods import clock_rate
    from nonebot_plugin_osubot.draw.score_details import dimensions
    from nonebot_plugin_osubot.draw.score_svg import build_score_svg
    from nonebot_plugin_osubot.schema.score import Mod

    original = SimpleNamespace(cs=4, ar=9, accuracy=8, drain=6, bpm=180, total_length=120, mode="osu")
    mods = [Mod(acronym=mod, settings={"speed_change": speed} if speed else None)]
    current = with_mods(copy(original), None, mods)
    attributes = SimpleNamespace(radius=36.5, preempt_ms=600, great_window_ms=31.5)
    rows = dimensions(original, current, 0, attributes, clock_rate(mods))
    svg = build_score_svg({"dimensions": rows, "bpm": f"{current.bpm:g}", "length": "1:00"})
    assert f">提前 {expected_ar} ms</text>" in svg
    assert f"判定 ±{expected_od:.1f} ms" in svg
    assert "半径 36.5 px" in svg
    assert f"{current.bpm:g} BPM  ·  1:00" in svg
    assert "ms/拍" not in svg


def test_lazer_details_are_separate_from_main_judgements():
    from nonebot_plugin_osubot.draw.score_details import extra_judgements

    row = _score(0, great=5, slider_tail_hit=0, large_tick_hit=3)
    row.maximum_statistics = {"large_tick_hit": 3, "slider_tail_hit": 2}
    row.score_version = "stable"
    assert not extra_judgements(row)
    row.score_version = "lazer"
    assert extra_judgements(row) == ["节点 3/3", "滑条尾 0/2"]
    catch = _score(2, large_tick_miss=2, large_bonus=26)
    catch.score_version = "lazer"
    assert extra_judgements(catch) == ["大果漏接 2", "香蕉 26"]


def test_score_svg_separates_combo_and_fail_position():
    import xml.etree.ElementTree as ET

    from nonebot_plugin_osubot.draw.score_svg import build_score_svg

    data = {
        "mode_code": "STD",
        "pp": "1,200.00",
        "components": {"aim": 710, "speed": 300, "accuracy": 111, "reading": 97},
        "dimensions": [{"key": "AR", "before": 9, "after": 10.3}],
        "combo_completion": "42.3%",
        "fail_position": 0.6,
        "density": [1, 2, 3, 4],
        "player_pp": 9500,
        "player_acc": 98.1,
        "fc_pp": 1400,
        "ss_pp": 1600,
        "ss_ratio": 0.75,
        "extra_judgements": ["节点 22/25"],
        "judgements": [{"label": "300", "value": 100}],
    }
    svg = build_score_svg(data)
    ET.fromstring(svg)
    for item in (
        "连击达成率  42.3%",
        "失败位置  ≈ 60.0%",
        "75.0%",
        "1,400",
        "1,600",
        "AR",
        "节点 22/25",
        "Reading",
        "9,500 pp",
        "98.10% ACC",
    ):
        assert item in svg
    passed = build_score_svg(dict(data, combo_is_full=True, fail_position=None))
    assert "失败位置" not in passed
    assert "FC 预估" not in passed
    assert "SS 预估" in passed


def test_projection_errors_keep_recorded_score_and_timeline(monkeypatch, tmp_path):
    from nonebot_plugin_osubot.draw import score_details

    def unavailable(*args):
        raise ValueError("missing statistics")

    monkeypatch.setattr(score_details, "score_projections", unavailable)
    path = tmp_path / "example.osu"
    path.write_text("[HitObjects]\n3,4,1000,1,0\n3,4,1200,1,0\n")
    beatmap = SimpleNamespace(mode="osu", count_circles=2, count_sliders=0, count_spinners=0)
    score = _score(great=2)
    details = score_details.score_analysis(path, score, beatmap, "osu", SimpleNamespace(effective_miss_count=1.2))
    assert "ss_pp" not in details
    assert details["effective_misses"] == 1.2
    assert sum(details["density"]) == 2
    assert score.pp == 200


def _map(mode=0, **fields):
    from nonebot_plugin_osubot.schema.score import UnifiedBeatmap

    return UnifiedBeatmap(
        id=12,
        set_id=34,
        title="Map",
        artist="Artist",
        creator="Mapper",
        version="Insane",
        total_length=100,
        mode=mode,
        stars=5.2,
        **fields,
    )


@pytest.mark.parametrize(
    ("mode", "stats", "maximum", "expected"),
    [
        (0, {"great": 45, "ok": 2, "meh": 1, "miss": 2, "slider_tail_hit": 20}, {"great": 100}, 0.5),
        (1, {"great": 16, "ok": 1, "miss": 3, "large_bonus": 30}, {"great": 80}, 0.25),
        (
            2,
            {"great": 15, "large_tick_hit": 2, "miss": 2, "large_tick_miss": 1, "small_tick_hit": 66},
            {"great": 75, "large_tick_hit": 25, "small_tick_hit": 201},
            0.2,
        ),
        (3, {"perfect": 10, "great": 3, "good": 3, "ok": 2, "meh": 1, "miss": 1}, {"perfect": 50}, 0.4),
    ],
)
def test_recent_list_uses_judged_objects_not_max_combo(tmp_path, mode, stats, maximum, expected):
    from nonebot_plugin_osubot.draw.score_details import recent_progress

    score = _score(mode, False, **stats)
    score.beatmap = _map(mode)
    score.score_version = "lazer"
    score.maximum_statistics = maximum
    assert recent_progress(score, tmp_path / "missing.osu") == pytest.approx(expected)


def test_recent_list_handles_partial_stable_totals_missing_maps_and_elapsed_time(tmp_path):
    from nonebot_plugin_osubot.draw.score_details import recent_progress

    path = tmp_path / "12.osu"
    score = _score(0, False, great=1, miss=1)
    score.score_version = "stable"
    score.maximum_statistics = {"great": 2}
    score.beatmap = _map(count_circles=3, count_sliders=1, count_spinners=1)
    assert recent_progress(score, path) == pytest.approx(0.4)
    score.beatmap = _map()
    assert recent_progress(score, path) is None
    path.write_text("[HitObjects]\n3,4,1000,1,0\n3,4,1200,1,0\n3,4,3000,1,0\n")
    assert recent_progress(score, path) == pytest.approx(2 / 3)
    score.beatmap.convert = True
    assert recent_progress(score, path) is None
    score.elapsed_ms = 37500
    assert recent_progress(score, path) == pytest.approx(0.375)


@pytest.mark.asyncio
async def test_recent_list_shows_progress_only_for_unfinished_plays(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock
    from xml.etree import ElementTree

    from nonebot_plugin_osubot.draw import bp
    from nonebot_plugin_osubot.draw.bp_svg import build_bp_svg

    info = SimpleNamespace(id=1, username="tester", country_code="CN", support_level=0, team=None, statistics=None)
    rows = [_score(0, False, great=60, miss=3), _score(0, True, great=100), _score(0, False, miss=0)]
    for score in rows:
        score.mods = []
        score.beatmap = _map(count_circles=60, count_sliders=40, count_spinners=0)
    monkeypatch.setattr(bp, "map_path", tmp_path)
    for method in ("get_pfm_img", "_player_avatar_data_uri", "_team_icon_data", "_banner"):
        monkeypatch.setattr(bp, method, AsyncMock(return_value=None))
    osu_file = AsyncMock()
    monkeypatch.setattr(bp, "ensure_osu_file", osu_file)
    render = AsyncMock()
    monkeypatch.setattr(bp, "render_bp_svg", render)

    await bp.draw_pfm("relist", 1, rows, rows, "osu", "osu", low_bound=3, info=info)
    payload = render.await_args.args[0]
    svg, height = build_bp_svg(payload)
    cards = ElementTree.fromstring(svg).findall('.//*[@data-role="beatmap-card"]')
    assert [c.get("data-index") for c in cards] == ["3", "4", "5"]
    assert "进度 63%" in "".join(cards[0].itertext())
    assert cards[1].find('.//*[@data-role="fail-progress"]') is None
    assert "进度 0%" in "".join(cards[2].itertext())
    await bp.draw_pfm("bp", 1, rows, rows, "osu", "osu", low_bound=1, high_bound=3, info=info)
    other, other_height = build_bp_svg(render.await_args.args[0])
    assert "fail-progress" not in other
    assert height == other_height
    osu_file.assert_not_awaited()


def test_catch_progress_uses_same_whole_map_for_both_views(tmp_path):
    from nonebot_plugin_osubot.draw.score_details import recent_progress, timeline

    score = _score(2, False, great=19, miss=1)
    score.score_version = "stable"
    score.maximum_statistics = {"great": 20}
    score.beatmap = _map(2, max_combo=200)
    path = tmp_path / "missing.osu"
    assert recent_progress(score, path) == 0.1
    assert timeline(path, score, "fruits")["judged_fraction"] == 0.1
    score.beatmap.convert = True
    assert timeline(path, score, "osu")["judged_fraction"] is None


@pytest.mark.parametrize("classic", [True, False])
def test_projections_use_whole_chart_and_lazer_slider_weights(monkeypatch, classic):
    from nonebot_plugin_osubot import pp

    score = _score(0, False, great=123, ok=20)
    score.score_version = "stable" if classic else "lazer"
    score.maximum_statistics = {"great": 143 if classic else 573, "slider_tail_hit": 193, "large_tick_hit": 116}

    def batch(requests):
        ss, fc = requests
        assert not ss.get("statistics") or ss["statistics"]["great"] == 573
        assert fc["acc"] == pytest.approx(97.673065 if classic else 98.04238, abs=0.00001)
        return [SimpleNamespace(pp=479), SimpleNamespace(pp=435)]

    monkeypatch.setattr(pp, "get_osu_calculator", lambda: SimpleNamespace(calculate_many=batch))
    assert pp.score_projections(score, "unused.osu", "osu", 573) == (435, 479)


def test_combined_nc_dt_keeps_custom_rate():
    from nonebot_plugin_osubot.mods import clock_rate
    from nonebot_plugin_osubot.schema.score import UnifiedScore

    data = _score().model_dump()
    data["mods"] = [{"acronym": "DT", "settings": {"speed_change": 1.2}}, {"acronym": "NC"}]
    score = UnifiedScore(**data)
    assert [m.acronym for m in score.mods] == ["NC"]
    assert clock_rate(score.mods) == 1.2


@pytest.mark.parametrize("broken", [False, True])
def test_repeated_failed_scores_share_verified_map_count(tmp_path, monkeypatch, broken):
    from concurrent.futures import ThreadPoolExecutor
    from unittest.mock import Mock
    from nonebot_plugin_osubot.draw import score_details as details

    path = tmp_path / "shared.osu"
    valid = "[HitObjects]\n3,4,1000,1,0\n3,4,1200,1,0\n3,4,3000,1,0\n"
    path.write_text("[HitObjects]\n3,4,invalid,1,0\n" if broken else valid)
    log = Mock()
    monkeypatch.setattr(details, "logger", log)
    score = _score(0, False, great=1, miss=1)
    score.score_version = "stable"
    score.maximum_statistics = {"great": 2}
    score.beatmap = _map()
    validate = Mock(wraps=details.validate_beatmap)
    checksum = Mock(wraps=details.osu_file_matches_checksum)
    monkeypatch.setattr(details, "validate_beatmap", validate)
    monkeypatch.setattr(details, "osu_file_matches_checksum", checksum)
    with ThreadPoolExecutor(max_workers=5) as pool:
        assert (
            list(pool.map(lambda _: details.recent_progress(score, path), range(10)))
            == [None if broken else 2 / 3] * 10
        )
    assert validate.call_count == checksum.call_count == 1
    assert log.debug.call_count == int(broken)
    path.write_text(valid + "3,4,3100,1,0\n")
    assert details.recent_progress(score, path) == 0.5
    assert validate.call_count == checksum.call_count == 2


@pytest.mark.parametrize(("mode", "field"), [(1, "great"), (3, "perfect")])
def test_failed_score_uses_playable_object_count_for_both_estimates(monkeypatch, mode, field):
    from nonebot_plugin_osubot import pp
    from nonebot_plugin_osubot.draw.score_details import score_analysis

    score = _score(mode, False, ok=1, miss=1, **{field: 10})
    score.score_version = "stable"
    score.maximum_statistics = {field: 12}
    original = SimpleNamespace(mode="osu", count_circles=35, count_sliders=5, count_spinners=0)
    converted = SimpleNamespace(n_circles=80, n_objects=120)
    count = 80 if mode == 1 else 120

    def batch(requests):
        ss, fc = requests
        assert ss["statistics"][field] == count
        assert fc["statistics"][field] == count - 1
        return [SimpleNamespace(pp=200), SimpleNamespace(pp=195)]

    from pathlib import Path

    monkeypatch.setattr(pp, "get_osu_calculator", lambda: SimpleNamespace(calculate_many=batch))
    data = score_analysis(Path("missing.osu"), score, original, "osu", SimpleNamespace(map_attributes=converted))
    assert (data["fc_pp"], data["ss_pp"]) == (195, 200)
    assert score.maximum_statistics == {field: 12}


@pytest.mark.parametrize(("mode", "count"), [(1, 741), (2, 630), (3, 1059)])
async def test_converted_score_card_uses_playable_objects(monkeypatch, tmp_path, mode, count):
    from unittest.mock import AsyncMock
    from nonebot_plugin_osubot.draw import score

    row = _score(mode, great=20)
    player = SimpleNamespace(id=1, username="player", statistics=None, team=None, support_level=0, country_code="CN")
    original = SimpleNamespace(
        id=2,
        beatmapset_id=1,
        version="test",
        mode="osu",
        mode_int=0,
        beatmapset=SimpleNamespace(artist="test", title="Title", user_id=2, creator="mapper"),
        status="ranked",
        owners=[],
        count_circles=379,
        count_sliders=193,
        count_spinners=1,
        accuracy=9.3,
        cs=3.3,
        ar=9.8,
        drain=6,
        total_length=120,
        bpm=270,
    )
    playable = SimpleNamespace(
        n_objects=count,
        n_circles=500,
        n_sliders=40,
        n_holds=293,
        cs=4,
        radius=None,
        preempt_ms=None,
        great_window_ms=None,
    )
    result = SimpleNamespace(stars=5, max_combo=711, map_attributes=playable)
    monkeypatch.setattr(score, "user_cache_path", tmp_path)
    monkeypatch.setattr(score, "_score_map_assets", AsyncMock(return_value=((result, None, {}), None)))
    for asset in ("_player_avatar_data_uri", "_team_icon_data", "_owner_avatar_data"):
        monkeypatch.setattr(score, asset, AsyncMock(return_value=None))
    render = AsyncMock(return_value=b"img")
    monkeypatch.setattr(score, "render_score_svg", render)
    await score.render_score_template(row, player, original, "", "osu")
    card = render.await_args.args[0]
    assert card["objects"] == f"{count:,}"
    assert card["combo"].endswith("/ 711x")
