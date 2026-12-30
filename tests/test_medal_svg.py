from io import BytesIO

from PIL import Image
import pytest


def _payload(count: int) -> dict:
    return {
        "me_name": "UID 42",
        "title": "已获得成就",
        "subtitle": f"共 {count} 个成就 · OSU",
        "total": count,
        "start": 1,
        "end": count,
        "achievements": [
            {
                "name": f"Achievement {index}",
                "grouping": "Skill & Dedication",
                "achieved_at": "2026-09-02",
                "icon_data": None,
            }
            for index in range(count)
        ],
    }


def test_achievement_svg_uses_five_columns_and_dynamic_height():
    from nonebot_plugin_osubot.draw.medal_svg import build_achievement_svg

    svg, height = build_achievement_svg(_payload(30))

    assert height == 248 + 32 + 6 * 111 + 5 * 14 + 48
    assert svg.count('data-role="achievement-card"') == 30
    assert "已获得成就" in svg
    assert "Achievement 29" in svg
    assert "OSUBOT ACHIEVEMENTS" in svg
    assert "UID 42" in svg
    assert "1–30   /   30" in svg
    assert svg.count('data-role="medal-group"') == 30
    assert svg.count('data-role="achieved-at"') == 30


@pytest.mark.asyncio
async def test_achievement_svg_raster_smoke():
    from nonebot_plugin_osubot.draw.medal_svg import render_achievement_svg

    result = await render_achievement_svg(_payload(6))

    with Image.open(BytesIO(result)) as image:
        assert image.size == (1800, 564)


def test_achievement_suggestions_keep_long_titles_without_reserving_a_date():
    from xml.etree import ElementTree

    from nonebot_plugin_osubot.draw.medal_svg import build_achievement_svg

    data = _payload(6)
    name = "成就名称" * 10
    data["achievements"][0]["name"] = name
    dated, dated_height = build_achievement_svg(data)
    assert dated.count('data-role="achieved-at"') == 6
    for item in data["achievements"]:
        item["achieved_at"] = ""
    data["title"] = "成就推荐"
    undated, height = build_achievement_svg(data)
    root = ElementTree.fromstring(undated)
    assert 'data-role="achieved-at"' not in undated
    assert name in "".join(root.itertext())
    first = root.find('.//*[@data-role="achievement-card"]')
    icon = first.find("{*}circle")
    title = first.find('.//*[@data-role="medal-name"]')
    assert float(icon.get("cx")) + float(icon.get("r")) < float(title.get("x"))
    assert "成就推荐" in undated
    assert height < dated_height
    rects = [node.find("{*}rect") for node in root.findall('.//*[@data-role="achievement-card"]')]
    assert [float(rect.get("x")) for rect in rects] == [48, 393, 738, 1083, 1428, 738]
    assert len({rect.get("height") for rect in rects[:5]}) == 1
