import base64
import asyncio
from io import BytesIO
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse
from unittest.mock import AsyncMock, Mock, patch

import nonebot
import pytest
from nonebot.adapters.onebot.v11 import Adapter as OnebotV11Adapter, Bot, Message, MessageSegment
from nonebug import App

from fake import fake_group_message_event_v11
from utils import make_mock_session, make_mock_user, patch_session


UTILS_MODULE = "nonebot_plugin_osubot.matcher.utils"
MATCHER_MODULE = "nonebot_plugin_osubot.matcher.bp_fix"
FAKE_IMAGE = b"BP_FIX_IMAGE"


def _score(pp=100.0, *, mode=0, misses=1, combo=900, map_combo=1000, objects=1000, rank="A"):
    from nonebot_plugin_osubot.schema.score import NewStatistics, UnifiedBeatmap, UnifiedScore

    return UnifiedScore(
        passed=True,
        pp=pp,
        rank=rank,
        ruleset_id=mode,
        score_version=None,
        accuracy=98.0,
        max_combo=combo,
        mods=[],
        total_score=950000,
        ended_at="2026-01-02T12:00:00",
        statistics=NewStatistics(miss=misses, great=objects - misses, ok=0, meh=0),
        beatmap=UnifiedBeatmap(
            id=1,
            set_id=2,
            creator="Mapper",
            mode=mode,
            total_length=180,
            checksum=None,
            title="Map",
            artist="Artist",
            version="Insane",
            max_combo=map_combo,
            count_circles=objects,
            count_sliders=0,
            count_spinners=0,
        ),
    )


def test_osu_fix_candidate_uses_max_combo_for_misses():
    from nonebot_plugin_osubot.draw.bp_fix import is_fix_candidate

    assert is_fix_candidate(_score(misses=10, objects=600, map_combo=1000))
    assert not is_fix_candidate(_score(misses=11, objects=600, map_combo=1000))


def test_osu_fix_candidate_requires_a_combo_break_below_rounded_98_percent():
    from nonebot_plugin_osubot.draw.bp_fix import is_fix_candidate

    assert is_fix_candidate(_score(misses=0, combo=979, map_combo=1000))
    assert not is_fix_candidate(_score(misses=0, combo=980, map_combo=1000))
    assert not is_fix_candidate(_score(misses=0, combo=999, map_combo=1000))
    assert not is_fix_candidate(_score(misses=0, combo=1009, map_combo=1030))
    assert not is_fix_candidate(_score(misses=0, combo=1000, map_combo=1000))
    assert not is_fix_candidate(_score(misses=0, combo=1000, rank="X"))
    assert is_fix_candidate(_score(misses=0, combo=900, rank="X"))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "misses", "combo", "expected"),
    [
        (0, 0, 999, False),
        (0, 11, 800, False),
        (0, 10, 800, True),
        (1, 0, 980, False),
        (1, 10, 800, True),
        (2, 11, 800, False),
        (2, 10, 800, True),
        (3, 31, 800, False),
        (3, 30, 800, True),
    ],
)
async def test_fix_checks_missing_map_combo_after_calculation(monkeypatch, mode, misses, combo, expected):
    from nonebot_plugin_osubot.api import get_server
    from nonebot_plugin_osubot.draw import bp_fix as fix

    score = _score(mode=mode, misses=misses, combo=combo, map_combo=None, objects=600)
    calculator = Mock()
    calculator.calculate.return_value = SimpleNamespace(pp=120.0, max_combo=1000, stars=5.0)
    monkeypatch.setattr(fix, "ensure_osu_file", AsyncMock(return_value="map.osu"))
    monkeypatch.setattr(fix, "get_osu_calculator", lambda: calculator)
    assert fix.is_fix_candidate(score)
    result = await fix._calculate_fixed_candidate(0, score, asyncio.Semaphore(1), get_server("osu"), True)
    assert (result is not None) == expected


@pytest.mark.parametrize("mode", range(4))
def test_fix_uses_weighted_bps_and_sorts_by_new_rank_even_for_small_changes(mode):
    from nonebot_plugin_osubot.draw.bp_fix import FixedCandidate, build_bp_fix_payload

    info = SimpleNamespace(id=1, username="player", country_code="CN", statistics=SimpleNamespace(pp=1000.0))
    scores = [_score(pp, mode=mode) for pp in (120, 100, 80)]
    scores[1].weighted_pp = 94.99
    fixed = [
        FixedCandidate(index=2, fixed_pp=99, max_combo=1000),
        FixedCandidate(index=0, fixed_pp=120.01, max_combo=1000),
        FixedCandidate(index=1, fixed_pp=98, max_combo=1000),
    ]
    payload = build_bp_fix_payload(info, scores, fixed, None)
    assert [item["old_rank"] for item in payload["entries"]] == [1, 3, 2]
    assert [item["new_rank"] for item in payload["entries"]] == [1, 2, 3]
    assert payload["gain"] == pytest.approx(120.01 + 99 * 0.95 + 98 * 0.95**2 - (120 + 94.99 + 80 * 0.95**2))
    assert payload["entries"][-1]["gain"] == -2
    assert [score.pp for score in scores] == [120, 100, 80]


def test_bp_fix_payload_reorders_scores_and_preserves_bonus_pp():
    from nonebot_plugin_osubot.draw.bp_fix import FixedCandidate, build_bp_fix_payload

    info = SimpleNamespace(
        id=1,
        username="player",
        country_code="CN",
        statistics=SimpleNamespace(pp=1000.0),
    )
    scores = [_score(100), _score(90)]

    payload = build_bp_fix_payload(info, scores, [FixedCandidate(index=1, fixed_pp=120, max_combo=1000)], None)

    assert payload["current_pp"] == 1000
    assert payload["gain"] == pytest.approx(29.5)
    assert payload["fixed_pp"] == pytest.approx(1029.5)
    assert payload["entries"][0]["old_rank"] == 2
    assert payload["entries"][0]["new_rank"] == 1
    assert payload["entries"][0]["gain"] == 30


def test_osu_fix_keeps_zero_gain_and_prioritises_fixed_scores_on_ties():
    from nonebot_plugin_osubot.draw.bp_fix import FixedCandidate, build_bp_fix_payload
    from nonebot_plugin_osubot.draw.bp_fix_svg import build_bp_fix_svg

    info = SimpleNamespace(id=1, username="player", country_code="CN", statistics=SimpleNamespace(pp=500))
    scores = [_score(120), _score(100), _score(90)]
    fixed = [FixedCandidate(1, 120, 1000), FixedCandidate(2, 90, 1000)]
    payload = build_bp_fix_payload(info, scores, fixed, None)
    assert [entry["new_rank"] for entry in payload["entries"]] == [1, 3]
    assert payload["gain"] == pytest.approx(19)
    svg, _ = build_bp_fix_svg(payload)
    assert "#2 → #1" in svg
    assert "#3 → #3" not in svg
    assert "+0.00" not in svg


@pytest.mark.asyncio
@pytest.mark.parametrize(("source", "expected_lazer"), [("ppysb", False), ("g0v0", True)])
async def test_bp_fix_uses_server_score_version_fallback(monkeypatch, source: str, expected_lazer: bool):
    from nonebot_plugin_osubot.api import get_server
    from nonebot_plugin_osubot.draw import bp_fix as bp_fix_module

    calculator = Mock()
    calculator.calculate.return_value = SimpleNamespace(pp=120.0, max_combo=1000, stars=5.0)
    monkeypatch.setattr(bp_fix_module, "ensure_osu_file", AsyncMock(return_value="map.osu"))
    monkeypatch.setattr(bp_fix_module, "get_osu_calculator", lambda: calculator)

    result = await bp_fix_module._calculate_fixed_candidate(
        0,
        _score(),
        asyncio.Semaphore(1),
        get_server(source),
        True,
    )

    assert result is not None
    assert ("CL" not in [m.acronym for m in calculator.calculate.call_args.kwargs["mods"]]) is expected_lazer


@pytest.mark.asyncio
@pytest.mark.parametrize("client", ["lazer", "stable"])
async def test_osu_fix_uses_real_hits_and_preserves_custom_mods(monkeypatch, client):
    from nonebot_plugin_osubot.api import get_server
    from nonebot_plugin_osubot.draw import bp_fix as fix
    from nonebot_plugin_osubot.schema.score import Mod, NewStatistics

    score = _score(misses=2, objects=600)
    score.mods = [Mod(acronym="DT", settings={"speed_change": 1.25})]
    score.score_version = client
    score.legacy_total_score = 1234567 if client == "stable" else None
    score.statistics = NewStatistics(
        great=582, ok=15, meh=1, miss=2, large_tick_hit=97, large_tick_miss=3, slider_tail_hit=295
    )
    score.maximum_statistics = {"great": 600, "slider_tail_hit": 300, "large_tick_hit": 100}
    original = score.model_dump()
    calculator = Mock()
    calculator.calculate.return_value = SimpleNamespace(pp=120.0, max_combo=1000, stars=5.0)
    monkeypatch.setattr(fix, "ensure_osu_file", AsyncMock(return_value="map.osu"))
    monkeypatch.setattr(fix, "get_osu_calculator", lambda: calculator)
    result = await fix._calculate_fixed_candidate(0, score, asyncio.Semaphore(1), get_server("osu"), client != "lazer")

    assert result is not None
    assert result.stars == 5
    request = calculator.calculate.call_args.kwargs
    stats = request["statistics"]
    assert (stats["great"], stats["ok"], stats["meh"], stats["miss"]) == (584, 15, 1, 0)
    assert (stats["large_tick_hit"], stats["large_tick_miss"], stats["slider_tail_hit"]) == (100, 0, 300)
    assert request["acc"] == score.accuracy
    assert request["legacy_total_score"] == score.legacy_total_score
    assert request["mods"][0].settings["speed_change"] == 1.25
    assert ("CL" in [m.acronym for m in request["mods"]]) == (client == "stable")
    assert score.model_dump() == original


def test_catch_legacy_statistics_do_not_double_count_droplets():
    from nonebot_plugin_osubot.draw.bp_fix import _fc_judgements
    from nonebot_plugin_osubot.schema.score import NewStatistics

    score = _score(mode=2)
    score.statistics = NewStatistics(great=691, large_tick_hit=299, large_tick_miss=1, miss=10, small_tick_miss=3)
    stable = _fc_judgements(score, False)
    lazer = _fc_judgements(score, True)
    assert (stable["great"], stable["large_tick_hit"]) == (700, 300)
    assert (lazer["great"], lazer["large_tick_hit"]) == (701, 300)
    assert stable["small_tick_miss"] == 3

    score.statistics = NewStatistics(great=690, ok=300, meh=80, good=3, miss=10)
    legacy = _fc_judgements(score, False)
    assert (legacy["great"], legacy["large_tick_hit"]) == (700, 300)
    assert (legacy["small_tick_hit"], legacy["small_tick_miss"]) == (80, 3)


@pytest.mark.asyncio
@pytest.mark.parametrize(("ruleset", "mode"), [(0, "osu"), (1, "taiko"), (2, "fruits"), (3, "mania")])
async def test_bf_includes_second_api_batch_and_keeps_the_official_weight(monkeypatch, tmp_path, ruleset, mode):
    from nonebot_plugin_osubot import api
    from nonebot_plugin_osubot.draw import bp, bp_fix as fix

    offsets = []

    async def fetch(url, *_):
        query = parse_qs(urlparse(url).query)
        assert query["mode"] == [mode]
        assert query["limit"] == ["100"]
        assert query["legacy_only"] == ["0"]
        offset = int(query["offset"][0])
        offsets.append(offset)
        rows = []
        for i in range(offset, offset + 100):
            rows.append(
                {
                    "id": i + 1,
                    "beatmap_id": i + 1,
                    "user_id": 42,
                    "ruleset_id": ruleset,
                    "accuracy": 0.99,
                    "ended_at": "2026-01-02T12:00:00Z",
                    "type": "solo_score",
                    "total_score": 990000,
                    "rank": "S",
                    "passed": True,
                    "mods": [],
                    "max_combo": 950 if i == 199 else 1000,
                    "has_replay": False,
                    "is_perfect_combo": i != 199,
                    "legacy_perfect": False,
                    "ranked": True,
                    "preserve": True,
                    "pp": 100,
                    "statistics": {"great": 984, "ok": 15, "miss": 1} if i == 199 else {"great": 965, "ok": 35},
                    "beatmap": {"id": i + 1, "beatmapset_id": 1000 + i, "mode": mode, "max_combo": 1000},
                    "weight": {"pp": 100 * 0.95**i if i else 99.99},
                }
            )
        return rows

    info = SimpleNamespace(id=42, username="player", country_code="CN", team=None, statistics=SimpleNamespace(pp=2500))
    calculator = Mock()
    calculator.calculate.return_value = SimpleNamespace(pp=125, max_combo=1000, stars=5.0)
    monkeypatch.setattr(api, "get_headers", AsyncMock(return_value={}))
    monkeypatch.setattr(api, "make_request", fetch)
    monkeypatch.setattr(fix, "get_user_info_data", AsyncMock(return_value=info))
    monkeypatch.setattr(fix, "ensure_osu_file", AsyncMock(return_value="map.osu"))
    monkeypatch.setattr(fix, "get_osu_calculator", lambda: calculator)
    monkeypatch.setattr(fix, "score_player_assets", AsyncMock(return_value={"banner": None}))
    monkeypatch.setattr(bp, "map_path", tmp_path)
    monkeypatch.setattr(bp, "get_pfm_img", AsyncMock(side_effect=OSError("cover unavailable")))
    render = AsyncMock(return_value=BytesIO(FAKE_IMAGE))
    monkeypatch.setattr(fix, "render_bp_fix_svg", render)

    assert (await fix.draw_bp_fix(42, True, mode)).getvalue() == FAKE_IMAGE
    assert sorted(offsets) == [0, 100]
    fix.ensure_osu_file.assert_awaited_once_with(1199, 200, None)
    payload = render.await_args.args[0]
    assert payload["gain"] == pytest.approx(25.01)
    assert payload["entries"][0]["cover_data"] is None
    assert (payload["entries"][0]["old_rank"], payload["entries"][0]["new_rank"]) == (200, 1)


def test_taiko_and_catch_use_combo_ceiling_but_only_taiko_accepts_zero_miss_breaks():
    from nonebot_plugin_osubot.draw.bp_fix import is_fix_candidate

    for mode in (1, 2):
        assert is_fix_candidate(_score(mode=mode, misses=10, objects=600))
        assert not is_fix_candidate(_score(mode=mode, misses=11, objects=1200))
    assert is_fix_candidate(_score(mode=1, misses=0, combo=979))
    assert not is_fix_candidate(_score(mode=1, misses=0, combo=980))
    assert not is_fix_candidate(_score(mode=2, misses=0, combo=800))
    assert not is_fix_candidate(_score(mode=2, misses=0, combo=800, map_combo=None))


def test_mania_fix_uses_low_judgements_or_the_independent_one_percent_miss_rule():
    from nonebot_plugin_osubot.draw.bp_fix import is_fix_candidate

    s = _score(mode=3, misses=20)
    s.statistics.good = 100
    s.statistics.ok = 8
    s.statistics.meh = 2
    assert is_fix_candidate(s)
    s.statistics.ok += 1
    assert not is_fix_candidate(s)
    s.statistics.ok = 60
    s.statistics.miss = 10
    assert is_fix_candidate(s)
    s.statistics.miss = 0
    assert not is_fix_candidate(s)
    s.statistics.ok = 28
    assert is_fix_candidate(s)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "hits", "maximum", "expected"),
    [
        (1, {"great": 968, "ok": 30, "miss": 2}, {}, {"great": 970, "ok": 30}),
        (
            2,
            {
                "great": 690,
                "large_tick_hit": 299,
                "large_tick_miss": 1,
                "miss": 10,
                "small_tick_hit": 70,
                "small_tick_miss": 30,
            },
            {},
            {"great": 700, "large_tick_hit": 300, "large_tick_miss": 0, "small_tick_hit": 70, "small_tick_miss": 30},
        ),
        (
            2,
            {"great": 691, "large_tick_hit": 299, "miss": 10, "small_tick_hit": 40, "small_tick_miss": 6},
            {"great": 700, "large_tick_hit": 300, "small_tick_hit": 46},
            {"great": 700, "large_tick_hit": 300, "small_tick_hit": 40, "small_tick_miss": 6},
        ),
        (
            3,
            {"perfect": 720, "great": 240, "good": 26, "ok": 6, "meh": 1, "miss": 7},
            {"perfect": 1000},
            {"perfect": 725, "great": 242, "good": 26, "ok": 6, "meh": 1},
        ),
        (
            3,
            {"perfect": 720, "great": 240, "good": 26, "ok": 6, "meh": 1, "miss": 7},
            {},
            {"perfect": 725, "great": 242, "good": 26, "ok": 6, "meh": 1},
        ),
        (3, {"good": 996, "miss": 4}, {}, {"perfect": 0, "great": 4, "good": 996}),
    ],
)
async def test_bf_reconstructs_fc_judgements_per_ruleset(monkeypatch, mode, hits, maximum, expected):
    from nonebot_plugin_osubot.api import get_server
    from nonebot_plugin_osubot.draw import bp_fix as fix
    from nonebot_plugin_osubot.schema.score import NewStatistics

    score = _score(mode=mode)
    score.statistics = NewStatistics(**hits)
    score.maximum_statistics = maximum
    original = score.model_dump()
    calculator = Mock()
    calculator.calculate.return_value = SimpleNamespace(pp=120.0, max_combo=1000, stars=5.0)
    monkeypatch.setattr(fix, "ensure_osu_file", AsyncMock(return_value="map.osu"))
    monkeypatch.setattr(fix, "get_osu_calculator", lambda: calculator)
    result = await fix._calculate_fixed_candidate(0, score, asyncio.Semaphore(1), get_server("osu"), True)
    assert result is not None
    request = calculator.calculate.call_args.kwargs
    assert request["mode"] == mode
    assert request["combo"] is None
    stats = request["statistics"]
    assert stats["miss"] == 0
    assert {k: stats[k] for k in expected} == expected
    assert score.model_dump() == original


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["ppysb", "g0v0"])
async def test_bp_fix_rejects_private_relax_modes_before_fetching(source: str):
    from nonebot_plugin_osubot.draw.bp_fix import draw_bp_fix
    from nonebot_plugin_osubot.exceptions import NetworkError

    with pytest.raises(NetworkError, match="RX/AP"):
        await draw_bp_fix(42, True, "rxosu", source)


def test_bp_fix_svg_contains_summary_and_entries():
    from nonebot_plugin_osubot.draw.bp_fix_svg import build_bp_fix_svg

    payload = {
        "mode": 0,
        "user": {"id": 1, "name": "player", "country": "CN", "avatar_data": None},
        "current_pp": 1000,
        "fixed_pp": 1029.5,
        "gain": 29.5,
        "candidate_count": 1,
        "entries": [
            {
                "old_rank": 2,
                "new_rank": 1,
                "title": "Map",
                "artist": "Artist",
                "version": "Insane",
                "mods": ["HD"],
                "accuracy": 98,
                "misses": 1,
                "combo": 900,
                "max_combo": 1000,
                "old_pp": 90,
                "fixed_pp": 120,
                "gain": 30,
            }
        ],
    }

    svg, height = build_bp_fix_svg(payload)

    assert height > 650
    assert 'width="1800"' in svg
    assert 'data-font="torus"' in svg
    assert "理论全连" in svg
    assert "标准模式" in svg
    assert 'data-role="bp-fix-entry"' in svg
    assert "#2 → #1" in svg
    assert "Artist  ·  Insane" in svg
    assert "+30.00" in svg
    assert "+29.50" in svg
    assert "900x → 1,000x" in svg
    assert "1 miss" in svg


@pytest.mark.parametrize(("mode", "label"), [(0, "标准模式"), (1, "太鼓模式"), (2, "接水果模式"), (3, "键盘模式")])
def test_bf_grid_wraps_long_labels_and_preserves_each_card(mode, label):
    from xml.etree import ElementTree

    from nonebot_plugin_osubot.draw.bp_fix import FixedCandidate, build_bp_fix_payload
    from nonebot_plugin_osubot.draw.bp_fix_svg import build_bp_fix_svg
    from nonebot_plugin_osubot.schema.score import Mod

    scores = [_score() for _ in range(6)]
    for score in scores:
        score.ruleset_id = mode
    info = SimpleNamespace(id=1, username="player", country_code="CN", statistics=SimpleNamespace(pp=1000.0))
    fixed = [FixedCandidate(i, 145 - i, 1000, 6.71) for i in range(6)]
    _, short = build_bp_fix_svg(build_bp_fix_payload(info, scores, fixed, None))
    scores[0].beatmap.title = "長い名前 & music " * 8 + "Fin"
    scores[0].mods = [Mod(acronym=m) for m in ("HD", "HR", "FL", "SD", "DT")]
    scores[0].mods[-1].settings = {"speed_change": 1.35}
    svg, height = build_bp_fix_svg(build_bp_fix_payload(info, scores, fixed, None))
    root = ElementTree.fromstring(svg)
    assert height > short
    assert label in svg
    assert "Fin" in svg
    assert "1.35×" in svg
    cards = root.findall(".//*[@data-role='bp-fix-entry']")
    assert len(cards) == 6
    panels = [node.find("{*}rect") for node in cards]
    assert len({rect.attrib["y"] for rect in panels[:5]}) == 1
    assert float(panels[0].attrib["y"]) + float(panels[0].attrib["height"]) < float(panels[5].attrib["y"])
    assert float(panels[5].attrib["x"]) * 2 + float(panels[5].attrib["width"]) == 1800


@pytest.mark.asyncio
async def test_bp_fix_svg_renders_to_jpeg():
    from nonebot_plugin_osubot.draw.bp_fix_svg import render_bp_fix_svg

    payload = {
        "mode": 0,
        "user": {"id": 1, "name": "player", "country": "CN", "avatar_data": None},
        "current_pp": 1000,
        "fixed_pp": 1010,
        "gain": 10,
        "candidate_count": 1,
        "entries": [
            {
                "old_rank": 2,
                "new_rank": 1,
                "title": "Map",
                "artist": "Artist",
                "version": "Insane",
                "mods": [],
                "accuracy": 98,
                "misses": 1,
                "combo": 900,
                "max_combo": 1000,
                "old_pp": 90,
                "fixed_pp": 100,
                "gain": 10,
            }
        ],
    }

    result = await render_bp_fix_svg(payload)

    assert result.getvalue().startswith(b"\xff\xd8")


@pytest.mark.asyncio
async def test_bp_fix_matcher_sends_image(app: App):
    from nonebot_plugin_osubot.matcher.bp_fix import bp_fix

    session = make_mock_session()
    session.scalar.return_value = make_mock_user(osu_id=114514, osu_name="player", osu_mode=0)
    event = fake_group_message_event_v11(message=Message("/fix"))
    expected = Message(
        [
            MessageSegment.reply(event.message_id),
            MessageSegment.image(file=f"base64://{base64.b64encode(FAKE_IMAGE).decode()}"),
        ]
    )

    with patch_session(UTILS_MODULE, session):
        with patch(f"{MATCHER_MODULE}.draw_bp_fix", new=AsyncMock(return_value=BytesIO(FAKE_IMAGE))) as draw:
            async with app.test_matcher(bp_fix) as ctx:
                adapter = nonebot.get_adapter(OnebotV11Adapter)
                bot = ctx.create_bot(base=Bot, adapter=adapter)
                ctx.receive_event(bot, event)
                ctx.should_call_send(event, expected, result={"message_id": 1})
                ctx.should_finished()

    draw.assert_awaited_once_with(114514, True, "osu", "osu")


def test_fix_page_uses_global_ranks_and_totals():
    from nonebot_plugin_osubot.draw.bp_fix import FixedCandidate, build_bp_fix_payload
    from nonebot_plugin_osubot.exceptions import NetworkError

    info = SimpleNamespace(id=1, username="player", country_code="CN", statistics=SimpleNamespace(pp=1000.0))
    scores = [_score(100) for _ in range(13)]
    fixed = [FixedCandidate(index=i, fixed_pp=150 - i, max_combo=1000) for i in range(13)]
    first = build_bp_fix_payload(info, scores, fixed, None)
    second = build_bp_fix_payload(info, scores, fixed, None, page=2)
    assert first["fixed_pp"] == second["fixed_pp"]
    assert first["pages"] == second["pages"] == 2
    assert len(first["entries"]) == 12
    assert [entry["new_rank"] for entry in second["entries"]] == [13]
    with pytest.raises(NetworkError, match="2 页"):
        build_bp_fix_payload(info, scores, fixed, None, page=3)
