from types import SimpleNamespace
from xml.etree import ElementTree

import pytest
from PIL import Image


def _payload(count=1, mode_id=0):
    from nonebot_plugin_osubot.draw.score_history import _judgements
    from nonebot_plugin_osubot.schema.score import NewStatistics
    from nonebot_plugin_osubot.utils import NGM

    stats = NewStatistics(
        perfect=1250,
        great=841,
        good=36,
        ok=21,
        meh=13,
        miss=7,
        large_tick_hit=101,
        small_tick_hit=80,
        small_tick_miss=4,
    )
    play = {
        "rank": "A",
        "score": 12_345_678,
        "accuracy": 98.25,
        "pp": 157.35,
        "combo": 1256,
        "mods": ["HD", "DT"],
        "stars": 7.81,
        "speed_changes": {"DT": "1.35×"},
        "judgements": _judgements(SimpleNamespace(ruleset_id=mode_id, statistics=stats)),
        "date": "2026.01.01 20:15",
        "score_version": "lazer",
    }
    return {
        "mode": NGM[str(mode_id)],
        "user": {"id": 123, "name": "Mio", "country": "CN", "pp": 3201.5, "global_rank": 1234},
        "map": {
            "id": 2468,
            "title": "Sun & Moon",
            "artist": "artist",
            "creator": "mapper",
            "version": "Extra",
            "bpm": 175,
            "stars": 5.25,
        },
        "source": "osu!",
        "generated_at": "2026/02/01 18:00:00",
        "disclaimer": "每种 Mod 组合的最佳成绩",
        "plays": [dict(play, index=i + 11, best=i == 0) for i in range(count)],
    }


@pytest.mark.parametrize(
    ("mode_id", "labels", "counts"),
    [
        (0, ["300", "100", "50", "MISS"], ["841", "21", "13", "7"]),
        (1, ["良", "可", "MISS"], ["841", "21", "7"]),
        (2, ["水果", "大果粒", "小果粒", "小果粒漏", "MISS"], ["841", "101", "80", "4", "7"]),
        (3, ["MAX", "300", "200", "100", "50", "MISS"], ["1,250", "841", "36", "21", "13", "7"]),
    ],
)
def test_history_keeps_every_judgement_and_score_field(mode_id, labels, counts):
    from nonebot_plugin_osubot.draw.score_history_svg import build_score_history_svg

    data = _payload(mode_id=mode_id)
    svg, _ = build_score_history_svg(data)
    root = ElementTree.fromstring(svg)
    assert [e.text for e in root.findall('.//*[@data-role="judgement"]')] == labels
    assert [e.text for e in root.findall('.//*[@data-role="judgement-count"]')] == counts
    assert root.get("data-font") == "torus"
    assert 'aria-label="★ 5.25"' in svg
    assert 'aria-label="★ 7.81"' in svg
    for field in (
        "Mio",
        "CN",
        "全球 #1,234",
        "3,201.5 pp",
        "UID 123",
        "Sun &amp; Moon",
        "artist",
        "Extra",
        "mapper",
        "175",
        "2468",
        "HD",
        "DT 1.35×",
        "12,345,678",
        "157.35",
        "98.25%",
        "1,256x",
        "最高分",
        "Lazer",
        "2026.01.01 20:15",
        data["generated_at"],
        data["disclaimer"],
    ):
        assert field in svg


@pytest.mark.parametrize("count", [1, 2, 5, 20, 100])
def test_history_pairs_scores_and_centers_the_last_card(count):
    from nonebot_plugin_osubot.draw.score_history_svg import build_score_history_svg

    svg, height = build_score_history_svg(_payload(count))
    root = ElementTree.fromstring(svg)
    cards = root.findall('.//*[@data-role="score-card"]')
    assert [int(c.get("data-index")) for c in cards] == list(range(11, count + 11))
    assert svg.count('data-role="best-score"') == 1
    assert svg.count('data-role="map-title"') == 1
    rects = [c.find("{*}rect") for c in cards]
    for left, right in zip(rects[::2], rects[1::2]):
        assert left.get("y") == right.get("y")
        assert float(left.get("x")) + float(left.get("width")) < float(right.get("x"))
    if count % 2:
        assert 2 * float(rects[-1].get("x")) + float(rects[-1].get("width")) == float(root.get("width"))
    assert float(rects[-1].get("y")) + float(rects[-1].get("height")) < height


@pytest.mark.asyncio
async def test_history_wraps_map_and_mods_without_clipping_or_shifting_neighbor():
    from nonebot_plugin_osubot.draw.score_history_svg import build_score_history_svg, render_score_history_svg

    data = _payload(3)
    _, original = build_score_history_svg(data)
    data["map"].update(title="长标题 " * 35 + "Finale", version="Very long difficulty " * 12 + "Ending")
    _, taller = build_score_history_svg(data)
    data["plays"][0].update(mods=["HD", "DT", "CL", "FL", "DA", "SD", "SO", "AC", "MR"], score_version="stable")
    data["plays"][1].update(rank="F", passed=False, score_version=None)
    svg, height = build_score_history_svg(data)
    assert height > taller > original
    assert all(t in svg for t in ("Finale", "Ending", "DT 1.35×", ">MR<", "Stable", "未通过"))
    root = ElementTree.fromstring(svg)
    first, second, third = root.findall('.//*[@data-role="pp"]')
    assert first.get("y") == second.get("y")
    assert float(third.get("y")) > float(first.get("y"))
    with Image.open(await render_score_history_svg(data)) as image:
        assert image.format == "JPEG"
        assert image.size == (int(root.get("width")), height)
