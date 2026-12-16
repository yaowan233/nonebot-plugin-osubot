import re
import time
from io import BytesIO
from types import SimpleNamespace

from PIL import Image
import pytest


def _image_uri(color: str = "#345678") -> str:
    import base64

    image = Image.new("RGB", (64, 64), color)
    output = BytesIO()
    image.save(output, "PNG")
    return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode()


def _bp_payload(count: int) -> dict:
    return {
        "mode": "osu",
        "section_title": "最佳成绩",
        "range_label": f"BP 1–{count}",
        "generated_at": "2026/01/01 00:00:00",
        "user": {
            "name": "player",
            "country": "CN",
            "support_level": 2,
            "avatar_data": _image_uri(),
            "team": {"short_name": "TEAM", "flag_data": _image_uri("#ff00aa")},
            "statistics": {"global_rank": 1, "pp": 1000},
        },
        "plays": [
            {
                "index": index + 1,
                "title": "Map",
                "artist": "Artist",
                "version": "Insane",
                "cover_data": _image_uri("#fafafa"),
                "pp": 100,
                "accuracy": 99,
                "stars": 5,
                "mods": [],
                "speed_changes": {},
                "date": "2026.01.01",
                "score_version": "lazer",
                "rank": "S",
                "combo": 1234,
            }
            for index in range(count)
        ],
    }


def test_bp_svg_profile_summary_and_team_alignment():
    from xml.etree import ElementTree

    from nonebot_plugin_osubot.draw.bp_svg import build_bp_svg

    payload = _bp_payload(2)
    payload["plays"][1].update(pp=300, accuracy=98, stars=6.25)
    svg, height = build_bp_svg(payload)
    root = ElementTree.fromstring(svg)
    assert root.get("data-font") == "torus"
    assert height == int(root.get("height"))
    team_icon = root.find(f'.//*[@href="{payload["user"]["team"]["flag_data"]}"]')
    team_label = next(t for t in root.findall(".//{*}text") if t.text == "TEAM")
    assert float(team_label.get("x")) > float(team_icon.get("x")) + float(team_icon.get("width"))
    assert all(
        s in svg for s in ("最佳成绩", "BP 1–2", "共 2 项", "200.00", "98.50%", "★ 6.25", "全球 #1", "1,000.0 pp")
    )
    assert all(s in svg for s in ("Map", "Artist", "Insane", "99.00%", "1,234x", "Lazer", "2026.01.01"))

    payload["section_title"] = "第一名成绩"
    firsts_svg, _height = build_bp_svg(payload)
    assert "第一名成绩" in firsts_svg


@pytest.mark.parametrize("count", [1, 4, 5, 6, 30, 51, 100, 200])
def test_bp_svg_fixed_five_columns_keep_every_play_in_one_image(count):
    from xml.etree import ElementTree

    from nonebot_plugin_osubot.draw.bp_svg import build_bp_svg

    payload = _bp_payload(count)
    svg, height = build_bp_svg(payload)
    root = ElementTree.fromstring(svg)
    cards = root.findall('.//*[@data-role="beatmap-card"]')
    assert root.get("width") == "1800"
    assert [int(card.get("data-index")) for card in cards] == list(range(1, count + 1))
    assert len(root.findall('.//*[@data-role="star-pill"]')) == count
    rects = [card.find("{*}rect") for card in cards]
    assert len({rect.get("width") for rect in rects}) == 1
    assert len({rect.get("y") for rect in rects}) == (count + 4) // 5
    for offset in range(0, count, 5):
        row = rects[offset : offset + 5]
        assert len({rect.get("y") for rect in row}) == 1
        assert float(row[0].get("x")) + float(row[-1].get("x")) + float(row[-1].get("width")) == 1800
        for left, right in zip(row, row[1:]):
            assert float(left.get("x")) + float(left.get("width")) < float(right.get("x"))
    assert float(rects[-1].get("y")) + float(rects[-1].get("height")) < height


def test_bp_svg_long_credits_and_speed_mods_wrap_inside_the_card():
    from xml.etree import ElementTree

    from nonebot_plugin_osubot.draw.bp_svg import build_bp_svg

    payload = _bp_payload(6)
    _, short_height = build_bp_svg(payload)
    payload["plays"][0].update(
        title="Frost Blossom " * 7 + "Finale",
        artist="作曲家 & Artist",
        version="[4K] " + "超长难度" * 10 + "Ending",
        mods=["HD", "DT", "FL", "HR", "SD", "CL"],
        speed_changes={"DT": "1.30×"},
        accuracy=100,
        pp=2123.45,
        score_version="stable",
    )
    svg, height = build_bp_svg(payload)
    cards = ElementTree.fromstring(svg).findall('.//*[@data-role="beatmap-card"]')
    labels = "".join(cards[0].itertext())
    assert height > short_height
    assert all(s in labels for s in ("Finale", "作曲家 & Artist", "Ending", "DT 1.30×", "CL", "2,123.45", "Stable"))
    assert "…" not in labels
    assert len({card.find('.//*[@data-role="pp"]').get("y") for card in cards[:5]}) == 1
    first = cards[0].find("{*}rect")
    bottom = float(first.get("y")) + float(first.get("height"))
    assert max(float(node.get("y")) for node in cards[0].findall("{*}text")) < bottom
    assert bottom < float(cards[-1].find("{*}rect").get("y"))


def test_bp_svg_empty_payload_has_safe_zero_summary():
    from nonebot_plugin_osubot.draw.bp_svg import build_bp_svg

    payload = {
        "mode": "osu",
        "section_title": "上传成绩",
        "range_label": "近 24 小时",
        "generated_at": "2026/08/14 15:42:27",
        "user": {
            "name": "player",
            "country": "CN",
            "support_level": 0,
            "avatar_data": _image_uri(),
            "team": None,
            "statistics": {},
        },
        "plays": [],
    }

    svg, _height = build_bp_svg(payload)

    assert "共 0 项" in svg
    assert "平均 PP" in svg


def test_mod_strip_hides_nm_and_preserves_custom_speed_mod_artwork():
    from nonebot_plugin_osubot.draw.svg_components import mod_strip

    assert mod_strip([], {}, x=0, y=0, icon_size=30, max_width=200) == ""
    assert mod_strip(["NM"], {}, x=0, y=0, icon_size=30, max_width=200) == ""

    svg = mod_strip(
        ["DT", "HD"],
        {"DT": "1.30×"},
        x=0,
        y=0,
        icon_size=30,
        max_width=200,
        preserve_artwork_ratio=True,
    )

    assert svg.count("<image") == 2
    assert 'width="42.1875" height="30"' in svg
    assert 'preserveAspectRatio="xMidYMid meet"' in svg
    assert "1.30×" in svg
    assert svg.index("1.30×") < svg.rindex("<image")
    backplate = svg.split("/>", 1)[0]
    assert "Q" not in backplate
    assert "H87.1875 L94.6875,15.0 L87.1875,30" in backplate
    assert 'stroke-linejoin="round"' in backplate
    assert 'data-role="mod-settings"' in svg
    assert '<text x="68.4375"' in svg
    assert 'x="94.6875" y="0" width="42.1875" height="30"' in svg


def test_info_and_score_history_use_the_unified_mod_strip():
    from nonebot_plugin_osubot.draw.info_svg import _bp_row
    from nonebot_plugin_osubot.draw.score_history_svg import _row

    shared = {
        "rank": "S",
        "mods": ["DT", "HD", "NM"],
        "speed_changes": {"DT": "1.30×"},
        "stars": 5,
        "pp": 100,
        "accuracy": 99,
    }
    info_svg, _height = _bp_row(shared, 0, 0)
    assert info_svg.count("<image") == 3  # Grade and both official glyphs.
    assert ">DT 1.30×</text>" in info_svg
    assert ">HD</text>" in info_svg
    assert ">NM</text>" not in info_svg
    # Cached payloads can still contain the old base star field; the only
    # badge must show the effective difficulty and never add a second row.
    long_row, long_height = _bp_row(
        {**shared, "base_stars": 4, "title": "Very long title " * 20, "mods": ["HD", "HR", "DT", "CL"]}, 1, 72
    )
    assert long_height == _height == 72
    assert long_row.count('data-role="star-pill"') == 1
    assert "★ 5.00" in long_row
    assert "★ 4.00" not in long_row
    assert "含模组" not in long_row

    history_svg = _row(
        {
            **shared,
            "index": 1,
            "score": 1_000_000,
            "combo": 500,
            "judgements": [],
            "date": "2026.01.01",
        },
        0,
    )
    assert history_svg.count("<image") == 2
    assert 'width="53.4375" height="38"' in history_svg
    assert 'x="1061.9375" y="342" width="53.4375" height="38"' in history_svg
    assert 'data-role="mod-settings"' in history_svg


@pytest.mark.asyncio
async def test_profile_uses_custom_background_before_remote_cover(tmp_path, monkeypatch):
    from importlib import import_module
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from PIL import Image

    module = import_module("nonebot_plugin_osubot.draw.info")
    monkeypatch.setattr(module, "user_cache_path", tmp_path)
    player = SimpleNamespace(id=42, cover_url="https://example.test/cover.jpg")
    directory = tmp_path / "42"
    directory.mkdir()
    custom = directory / "info.png"
    Image.new("RGB", (80, 40), "#ff0055").save(custom)

    async def fetch(_url, path):
        Image.new("RGB", (80, 40), "#4488ff").save(path)

    fetch = AsyncMock(side_effect=fetch)
    monkeypatch.setattr(module, "get_pfm_img", fetch)
    personal = await module._profile_background(player, "osu")
    fetch.assert_not_awaited()
    custom.unlink()
    official = await module._profile_background(player, "osu")
    fetch.assert_awaited_once()
    assert personal.startswith("data:image/jpeg;")
    assert official.startswith("data:image/jpeg;")
    assert personal != official
    player.cover = SimpleNamespace(url="https://example.test/active-preset.jpg")
    await module._profile_background(player, "osu")
    assert fetch.await_args.args[0] == player.cover.url
    player.cover = None
    player.cover_url = None
    assert await module._profile_background(player, "osu") is None


def test_info_svg_renders_badges_grades_and_trend_on_the_shared_stage():
    from nonebot_plugin_osubot.draw.info_svg import WIDTH, build_info_svg

    badge = {
        "image_data": _image_uri("#ff3f8e"),
        "description": "Tournament Champion",
        "awarded_at": "2026-01-01",
    }
    payload = {
        "id": 1,
        "username": "player",
        "country_code": "CN",
        "mode": "fruits",
        "badges": [badge] * 9,
        "rank_history": [5, 4, 3, 3],
        "xh_change": "(+1)",
        "statistics": {
            "global_rank": 3,
            "global_rank_percent": 0.000001,
            "level": {"current": 100, "progress": 50},
            "grade_counts": {"ssh": 1, "ss": 2, "sh": 3, "s": 4, "a": 5},
        },
    }

    svg, height = build_info_svg(payload)
    _plain_svg, plain_height = build_info_svg({**payload, "badges": None})

    assert WIDTH == 1120
    assert plain_height < height
    import xml.etree.ElementTree as ET

    labels = " ".join(ET.fromstring(svg).itertext())
    assert labels.count("Tournament Champion") == 9
    assert "资料徽章 · 9 枚" in svg
    assert "接水果模式 · CTB" in svg
    assert svg.count('width="70" height="34"') == 5
    assert 'data-role="delta"' in svg
    assert "近4天全球排名" in svg
    assert ">#5</text>" in svg
    assert ">#3</text>" in svg
    assert all(label not in labels for label in ("账号年龄", "日均游玩", "平均单次", "命中准确率"))
    assert all(
        label in labels
        for label in ("游玩次数", "累计命中", "排名总分", "总分", "游玩时长", "最高连击", "回放观看", "资料徽章")
    )
    assert ">暂无最佳成绩</text>" in svg


@pytest.mark.parametrize(
    ("history", "runs", "dots", "labels"),
    [
        ([51, 56, 54], [3], 0, ("#51", "#54", "最低 #56", "第 1 天", "第 3 天")),
        ([1] * 90, [90], 2, ("#1", "首日", "第 90 天")),
        ([3, 4, None, 5], [2], 1, ("#3", "#5", "最低 #5", "第 4 天")),
        ([1], [], 1, ("#1", "首日")),
        ([None, 0], [], 0, ("暂无排名记录",)),
        ([], [], 0, ("暂无排名记录",)),
    ],
)
def test_profile_rank_history_matches_the_series(history, runs, dots, labels):
    import xml.etree.ElementTree as ET
    from nonebot_plugin_osubot.draw.info_svg import _trend

    svg = ET.fromstring(f"<svg>{_trend({'rank_history': history})}</svg>")
    lines = svg.findall("polyline")
    assert [len(line.get("points").split()) for line in lines] == runs
    assert len(svg.findall("circle")) == dots
    assert set(labels) <= {node.text for node in svg.findall("text")}
    if dots == 2:
        assert all(dot.get("fill") == lines[0].get("stroke") for dot in svg.findall("circle"))
    if history == [51, 56, 54]:
        heights = [float(point.split(",")[1]) for point in lines[0].get("points").split()]
        assert heights[0] < heights[2] < heights[1]


@pytest.mark.parametrize(("count", "columns", "rows"), [(9, 3, 3), (28, 4, 7)])
def test_profile_badge_grid_uses_reference_row_count(count, columns, rows):
    import xml.etree.ElementTree as ET
    from nonebot_plugin_osubot.draw.info_svg import _badges

    body, _ = _badges([{"description": f"badge-{i}"} for i in range(count)], 0)
    cells = [n for n in ET.fromstring(f"<svg>{body}</svg>").iter("text") if (n.text or "").startswith("badge-")]
    assert len(cells) == count
    assert len({n.get("x") for n in cells}) == columns
    assert len({n.get("y") for n in cells}) == rows


@pytest.mark.parametrize(("count", "date_step"), [(3, 39), (16, 25)])
def test_badge_date_follows_its_caption_within_a_shared_row(count, date_step):
    from xml.etree import ElementTree
    from nonebot_plugin_osubot.draw.info_svg import _badges

    badges = [
        {"description": "Cup", "awarded_at": "2026-01-01"},
        {"description": "Tournament Competition Winning Team", "awarded_at": "2026-02-02"},
    ] + [{} for _ in range(count - 2)]
    markup, _ = _badges(badges, 0)
    nodes = ElementTree.fromstring(f"<svg>{markup}</svg>").findall("text")[1:]
    columns = {}
    for node in nodes:
        columns.setdefault(node.get("x"), []).append(float(node.get("y")))
    short, long = columns.values()
    assert len(short) == 2
    assert len(long) > 2
    assert short[-1] - short[-2] == pytest.approx(date_step)
    assert long[-1] - long[-2] == pytest.approx(date_step)
    assert short[0] > long[0]
    assert short[-1] < long[-1]
    assert short[0] + short[-1] == pytest.approx(long[0] + long[-1])


def test_profile_wrap_keeps_a_word_that_fits_without_an_ellipsis():
    from nonebot_plugin_osubot.draw.info_svg import _wrap_label

    assert _wrap_label("Frost Blossom Cup 2023 Winning Team", 159, 22) == ["Frost Blossom", "Cup 2023", "Winning Team"]


@pytest.mark.parametrize(("level", "top"), [(60, "#f0e4a8"), (102, "#ffe957"), (107, "#97dcff"), (113, "#ffe957")])
def test_level_seal_uses_the_same_finish_at_both_card_sizes(level, top):
    import xml.etree.ElementTree as ET
    from nonebot_plugin_osubot.draw.player_card import level_seal

    for size in (28, 55):
        svg = ET.fromstring(f"<svg>{level_seal(5, 8, level, size)}</svg>")
        gradient = svg.find("defs/linearGradient")
        assert gradient.get("x1") == gradient.get("x2")
        assert gradient.find("stop").get("stop-color") == top
        assert svg.find("text").text == str(level)


def test_score_ranked_badge_and_player_rank_have_independent_colours():
    from xml.etree import ElementTree
    from nonebot_plugin_osubot.draw.score_svg import _render_identity, _render_map_strip

    def fragment(markup):
        return ElementTree.fromstring(f"<svg>{markup}</svg>")

    ranked = fragment(_render_map_strip({"status": "ranked"}))
    assert ranked.find(".//text[.='RANKED']").get("fill") == "#88ff82"
    assert ranked.find(".//rect[@fill='#160b0e']").get("stroke") == "#72ba66"
    pending = fragment(_render_map_strip({"status": "PENDING"}))
    assert pending.find(".//text[.='PENDING']").get("fill") == "#f2cf7a"

    player = fragment(_render_identity({"global_rank": 54, "global_rank_percent": 0.0001}))
    assert player.find(".//text[.='全球']").get("fill") == "#ffffff"
    assert player.find(".//text[.='#54']").get("data-gradient-stops").split()[-1] == "#f17ab1"


def test_info_svg_keeps_pp_unit_and_bp_shade_clear_of_content():
    from nonebot_plugin_osubot.draw.info_svg import build_info_svg
    from nonebot_plugin_osubot.draw.svg_render import text_width

    payload = {
        "id": 1,
        "username": "player",
        "country_code": "CN",
        "mode": "fruits",
        "statistics": {
            "global_rank": 3,
            "global_rank_percent": 0.000001,
            "country_rank": 2,
            "pp": 26_925.2,
            "level": {"current": 122, "progress": 63},
        },
        "best_plays": [{"rank": "X", "title": "Map", "stars": 10.3, "pp": 1601}],
    }

    svg, height = build_info_svg(payload)

    assert "资料徽章 ·" not in svg
    assert ">中国排名</text>" in svg
    assert ">#2</text>" in svg
    import xml.etree.ElementTree as ET

    nodes = {n.text: n for n in ET.fromstring(svg).iter("{http://www.w3.org/2000/svg}text")}
    pp = nodes[".20"]
    end = float(pp.get("x")) + text_width(pp.text, int(pp.get("font-size")), font_kind="torus-semibold")
    assert float(nodes["pp"].get("x")) >= end + 6
    assert float(nodes["pp"].get("x")) < float(nodes["全球排名"].get("x")) - 30
    assert height < 1450


def test_bmap_svg_uses_map_style_and_keeps_all_difficulties_and_tags():
    from nonebot_plugin_osubot.draw.map_svg import MODE_GLYPHS, build_bmap_svg

    tags = "alpha beta gamma delta epsilon zeta eta theta final-tag"
    difficulty = {
        "id": 123,
        "mode": 0,
        "version": "Another",
        "length": "1:23",
        "stars": 5.2,
        "plays": 100,
        "passes": 42,
        "combo": 456,
        "cs": 4,
        "ar": 9,
        "od": 8,
        "hp": 6,
        "owners": [],
    }
    payload = {
        "set": {
            "id": 456,
            "title": "Map title",
            "artist": "Artist",
            "creator": "Mapper",
            "status": "ranked",
            "ranked_date": "2026.01.01",
            "source": "Source",
            "bpm": 180,
            "plays": 1000,
            "passes": 500,
            "favourites": 12,
            "duration": "2:34",
            "tags": tags,
        },
        "difficulties": [difficulty, {**difficulty, "id": 124, "stars": 7.1}],
        "show_difficulty_owners": False,
    }

    svg, height = build_bmap_svg(payload)

    assert 'data-font="torus" data-artwork-align="right" width="1800"' in svg
    assert svg.count(">Map title</text>") == 1
    assert "谱面集  ·  BEATMAPSET" in svg
    assert "SID 456" in svg
    assert 'id="bmap-spectrum-gradient"' in svg
    assert svg.count('data-role="spectrum-node"') == 2
    assert svg.count('data-role="star-pill"') == 2
    assert svg.count('data-role="difficulty-row"') == 2
    assert svg.count('data-role="difficulty-param"') == 8
    assert svg.count('data-role="pass-progress"') == 2
    assert svg.count(">最大连击</text>") == 1
    assert svg.count(">42.0%</text>") == 2
    assert "BID 123" in svg
    assert "BID 124" in svg
    assert MODE_GLYPHS[0] in svg
    assert "final-tag" in svg
    assert "暂无评分" in svg
    assert "暂无标签" not in svg
    payload["set"]["cover"] = _image_uri()
    payload["set"]["tags"] = "repeated-tag " * 64 + "last-tag"
    payload["set"]["community_tags"] = ["flow aim", "alt"]
    payload["set"]["title_unicode"] = "曲名"
    payload["difficulties"][1]["version"] = "Long Collaboration " * 6 + "Last"
    payload["difficulties"][1]["stars"] = 5.2
    payload["difficulties"][1]["plays"] = 0
    detailed, expanded = build_bmap_svg(payload, external_background=True)
    assert expanded > height
    assert payload["set"]["cover"] not in detailed
    assert "last-tag" in detailed
    assert "Last" in detailed
    assert "玩家标签" in detailed
    assert "flow" in detailed
    assert "曲名" in detailed
    assert "罗马字" in detailed
    assert "Map title" in detailed
    assert detailed.count('data-role="spectrum-node"') == 2
    nodes = re.findall(r'data-role="spectrum-node" cx="([\d.]+)" cy="([\d.]+)"', detailed)
    assert nodes[0][0] == nodes[1][0]
    assert nodes[0][1] != nodes[1][1]
    assert "4200.0%" not in detailed


def test_map_svg_only_shows_star_change_card_for_actual_change_and_wraps_tags():
    from nonebot_plugin_osubot.draw.map_svg import MAP_HEIGHT, build_map_svg

    payload = {
        "set": {
            "id": 456,
            "title": "Map title",
            "artist": "Artist",
            "creator": "Mapper",
            "status": "ranked",
            "ranked_date": "2026.01.01",
            "source": "Source",
            "favourites": 12,
            "tags": ["alpha", "beta", "gamma", "final-tag"],
        },
        "map": {
            "id": 123,
            "mode_int": 0,
            "version": "Another",
            "stars": 5.2,
            "original_stars": 5.2,
            "ss_pp": 123,
            "max_combo": 456,
            "bpm": 180,
            "duration": "2:34",
            "objects": 100,
            "circles": 30,
            "sliders": 60,
            "spinners": 10,
            "plays": 1000,
            "passes": 500,
            "rating": 10.0,
            "rating_votes": 1,
            "rating_distribution": [0] * 9 + [1],
            "mods": [],
            "stats": [
                {"key": key, "name": name, "before": value, "after": value}
                for key, name, value in (
                    ("CS", "圆圈大小", 4),
                    ("AR", "接近速度", 9),
                    ("OD", "判定难度", 8),
                    ("HP", "体力消耗", 6),
                )
            ],
            "object_labels": ("圆圈", "滑条", "转盘"),
        },
    }

    unchanged_svg, _height = build_map_svg(payload)

    assert 'data-role="star-change-card"' not in unchanged_svg
    assert f'width="1800" height="{MAP_HEIGHT}" viewBox="0 0 1800 {MAP_HEIGHT}"' in unchanged_svg
    assert 'data-role="map-stats-panel"' in unchanged_svg
    assert ">谱面属性</text>" in unchanged_svg
    assert "难度星级评定" not in unchanged_svg
    assert "模组加成" not in unchanged_svg
    assert "NoMod" not in unchanged_svg
    assert 'data-role="map-tags"' in unchanged_svg
    assert "final-tag" in unchanged_svg
    assert ">123.0</text>" in unchanged_svg
    assert 'fill="#f6b923"' in unchanged_svg

    payload["map"]["stars"] = 5.5
    payload["map"]["mods"] = ["NM", "HD", "HR"]
    changed_svg, _height = build_map_svg(payload)

    assert 'data-role="star-change-card"' in changed_svg
    assert "难度星级评定" in changed_svg
    assert "★ +0.30" in changed_svg
    assert "模组加成: NM, HD, HR" in changed_svg
    assert ">谱面属性 · 模组前后对比</text>" in changed_svg

    payload["map"]["stars"] = 5.0
    decreased_svg, _height = build_map_svg(payload)
    assert 'data-role="star-change-card"' in decreased_svg
    assert "★ -0.20" in decreased_svg

    payload["scenario"] = {
        "label": "98% · 1 miss · 400x · 1.2x rate · lazer",
        "pp": 234.5,
        "stars": 5.8,
        "points": [
            {"accuracy": 98, "pp": 234.5, "selected": True},
            {"accuracy": 100, "pp": 280.0, "selected": False},
        ],
    }
    scenario_svg, scenario_height = build_map_svg(payload)
    assert scenario_height == MAP_HEIGHT
    assert 'data-role="performance-scenario"' in scenario_svg
    assert 'data-role="scenario-point" data-selected="true"' in scenario_svg
    assert "98% · 1 miss · 400x · 1.2x rate · lazer" in scenario_svg
    assert ">234.5</text>" in scenario_svg


@pytest.mark.parametrize(
    ("rank", "percent", "expected"),
    [
        (100, 0.5, ("#fbef78", "#9792e7")),
        (101, 0.00049, ("#38bdf8", "#c026d3")),
        (1000, 0.00249, ("#4ade80", "#15803d")),
        (5000, 0.00499, ("#22d3ee", "#0891b2")),
        (25_000, 0.0249, ("#eab308", "#b45309")),
        (50_000, 0.0499, ("#94a3b8", "#64748b")),
        (250_000, 0.249, ("#b45309", "#7c2d12")),
        (500_000, 0.499, ("#78716c", "#57534e")),
        (500_001, 0.5, ("#9ca3af", "#6b7280")),
    ],
)
def test_info_global_rank_tier_colors(rank, percent, expected):
    from nonebot_plugin_osubot.draw.player_card import rank_colors

    assert rank_colors({"global_rank": rank, "global_rank_percent": percent}) == expected


@pytest.mark.asyncio
@pytest.mark.no_cover
async def test_native_bp_raster_stays_inside_local_budget():
    from nonebot_plugin_osubot.draw.bp_svg import render_bp_svg
    from nonebot_plugin_osubot.draw.svg_render import warm_up_native_renderer

    payload = _bp_payload(20)

    # Production performs this same warm-up in a background startup task. Keep
    # the budget focused on steady-state local rendering instead of import,
    # FreeType font loading, and the first resvg call.
    await warm_up_native_renderer()
    started = time.perf_counter()
    result = await render_bp_svg(payload)
    elapsed = time.perf_counter() - started

    with Image.open(result) as image:
        assert image.width == 1800
        assert image.height > 1000
        # Plain artwork and the white caption surface stay light below the header.
        assert min(image.getpixel((190, 470))) > 235
        assert min(image.getpixel((350, 545))) > 235
    # A typical local run stays around 0.6s. GitHub's shared Linux runners can
    # take roughly twice as long inside native resvg, so keep enough headroom
    # for host variance while still catching meaningful regressions.
    assert elapsed < 1.5


def test_info_only_recalculates_stars_for_difficulty_mods():
    from nonebot_plugin_osubot.draw.info import _has_star_rating_mod

    assert _has_star_rating_mod(SimpleNamespace(mods=[SimpleNamespace(acronym="DT")]))
    assert _has_star_rating_mod(SimpleNamespace(mods=[SimpleNamespace(acronym="DA")]))
    assert not _has_star_rating_mod(SimpleNamespace(mods=[SimpleNamespace(acronym="HD")]))
    assert not _has_star_rating_mod(SimpleNamespace(mods=[SimpleNamespace(acronym="CL")]))


def _friend_payload(count: int) -> dict:
    friends = [
        {
            "avatar": _image_uri(),
            "name": f"player-{index}",
            "uid": 1000 + index,
            "country": "CN",
            "online": index % 2 == 0,
            "mutual": index % 3 == 0,
            "supporter": index % 5 == 0,
        }
        for index in range(count)
    ]
    return {
        "me_name": "player",
        "me_uid": 42,
        "me_avatar": _image_uri(),
        "sort_label": "默认",
        "total": 87,
        "mutual_count": 5,
        "online_count": 8,
        "start": 1,
        "end": count,
        "friends": friends,
    }


def test_friend_svg_dynamic_height_and_badges():
    from xml.etree import ElementTree

    from nonebot_plugin_osubot.draw.friend_svg import build_friend_svg

    svg, height = build_friend_svg(_friend_payload(15))

    root = ElementTree.fromstring(svg)
    rows = root.findall('.//*[@data-role="friend-row"]')
    assert len(rows) == 15
    dots = [row.find('.//*[@data-role="presence"]') for row in rows]
    assert len({dot.get("cx") for dot in dots}) == 2
    assert len({dot.get("cy") for dot in dots}) == 8
    assert [dot.get("fill") for dot in dots].count("#16b984") == 8
    assert height == 386 + 8 * 66 + 24 + 48
    assert svg.count('data-role="mutual"') == 5
    assert svg.count("#ff69ac") == 3
    assert all(label in svg for label in ("CN", "UID 1000", "player", "好友列表", "好友总数", "87", "互关", "在线"))
    assert "排序  默认" in svg
    assert "1–15" in svg

    small_svg, small_height = build_friend_svg(_friend_payload(6))
    assert small_height == height - 5 * 66
    assert small_svg.count('data-role="friend-row"') == 6


@pytest.mark.asyncio
@pytest.mark.no_cover
async def test_friend_svg_raster_smoke():
    from nonebot_plugin_osubot.draw.friend_svg import render_friend_svg

    result = await render_friend_svg(_friend_payload(10))

    with Image.open(BytesIO(result)) as image:
        assert image.size == (1800, 788)


def _recommend_item(index: int, *, mod: str = "NM", stars: float = 5.21) -> dict:
    return {
        "title": f"Recommended Map {index}",
        "map_id": 100000 + index,
        "stars": stars,
        "mod_str": mod,
        "pred_pp": 300.0 + index,
        "pred_acc": 98.5,
        "cover": _image_uri(),
    }


def _recommend_payload() -> dict:
    return {
        "username": "player",
        "player_id": 12345678,
        "mode": "osu",
        "avatar": _image_uri(),
        "total_count": 12,
        "section_titles": ["综合推荐", "基础推荐", "稳健推荐", "进阶推荐"],
        "overall": {"title": "综合推荐", "items": [_recommend_item(i, mod="DT" if i == 1 else "NM") for i in range(6)]},
        "side": [
            {"key": "easy", "title": "基础推荐", "items": [_recommend_item(10 + i, stars=3.9) for i in range(2)]},
            {"key": "medium", "title": "稳健推荐", "items": [_recommend_item(20 + i, stars=4.6) for i in range(2)]},
            {"key": "hard", "title": "进阶推荐", "items": [_recommend_item(30 + i, stars=6.8) for i in range(2)]},
        ],
        "flat": None,
    }


def test_recommend_svg_sections_layout():
    from nonebot_plugin_osubot.draw.recommend_svg import build_recommend_svg

    svg, height = build_recommend_svg(_recommend_payload())

    assert height == 1220
    assert svg.count('data-role="star-pill"') == 12
    assert "综合推荐  #6" in svg
    assert "基础推荐  #1" in svg
    assert "稳健推荐  #1" in svg
    assert svg.count('data-role="recommend-card"') == 12
    assert "综合推荐" in svg
    assert "基础推荐" in svg
    assert "稳健推荐" in svg
    assert "进阶推荐" in svg
    assert "UID 12345678" in svg
    assert "OSUBOT RECOMMEND" in svg
    assert "★ 5.21" in svg
    assert ">DT</text>" in svg
    assert ">NM</text>" not in svg  # NM 不再占用标签位


def test_recommend_svg_keeps_complete_titles_evidence_and_predictions():
    from xml.etree import ElementTree

    from nonebot_plugin_osubot.draw.recommend_svg import build_recommend_svg

    payload = _recommend_payload()
    _, original_height = build_recommend_svg(payload)
    item = payload["overall"]["items"][0]
    item.update(
        title="星空下的乐章" * 8,
        artist="Artist",
        version="Insane",
        weighted_gain=3.52,
        evidence_line="1 Miss 目标 · 1893x · 21/32 人支持目标" * 2,
        cover=None,
        mod_str="HDDT",
    )
    svg, height = build_recommend_svg(payload)
    root = ElementTree.fromstring(svg)
    first, *rest = root.findall('.//*[@data-role="recommend-card"]')
    assert height > original_height
    for role, field in (("title", "title"), ("evidence", "evidence_line")):
        lines = first.findall(f'.//*[@data-role="{role}"]')
        assert len(lines) > 1
        assert "".join(line.text for line in lines).replace(" ", "") == item[field].replace(" ", "")
    values = list(first.itertext())
    assert {"BID 100000", "Artist  ·  Insane", "HD", "DT", "+3.52 pp", "98.50%"}.issubset(values)
    assert "url(#bp-missing)" in svg
    assert len({c.find("{*}rect").get("height") for c in [first, *rest[:4]]}) == 1


def test_recommend_svg_flat_mode_centers_remainder_and_continues_numbering():
    from xml.etree import ElementTree

    from nonebot_plugin_osubot.draw.recommend_svg import build_recommend_svg

    payload = _recommend_payload()
    flat = [_recommend_item(i) for i in range(8)]
    payload.update({"overall": None, "side": [], "flat": flat, "total_count": 8, "section_titles": ["推荐列表"]})

    svg, height = build_recommend_svg(payload)

    assert height == 951
    cards = ElementTree.fromstring(svg).findall('.//*[@data-role="recommend-card"]')
    assert [float(card.find("{*}rect").get("x")) for card in cards] == [
        48,
        393,
        738,
        1083,
        1428,
        393,
        738,
        1083,
    ]
    assert svg.count('data-role="recommend-card"') == 8
    assert "综合推荐" not in svg
    assert ">#5</text>" in svg
    assert ">#6</text>" in svg
    assert ">#8</text>" in svg


@pytest.mark.asyncio
@pytest.mark.no_cover
async def test_recommend_svg_raster_smoke():
    from nonebot_plugin_osubot.draw.recommend_svg import render_recommend_svg

    result = await render_recommend_svg(_recommend_payload())

    with Image.open(BytesIO(result)) as image:
        assert image.size == (1800, 1220)


@pytest.mark.parametrize("history", [(3492, 3828), (2, 9), (1123456, 1123457)])
def test_profile_rank_arrow_is_centered_between_visible_digits(history):
    import re
    import xml.etree.ElementTree as ET
    from nonebot_plugin_osubot.draw.info_svg import _trend
    from nonebot_plugin_osubot.draw.svg_render import font_for_text

    root = ET.fromstring(f"<svg>{_trend({'rank_history': history})}</svg>")
    boxes = []
    for rank in history:
        node = next(n for n in root.iter("text") if n.text == f"#{rank:,}")
        x, y = float(node.get("x")), float(node.get("y"))
        font = font_for_text(node.text, int(node.get("font-size")), font_kind="torus-semibold")
        left, top, right, bottom = font.getbbox(node.text, anchor="ls")
        boxes.append((x + left, y + top, x + right, y + bottom))
    arrow = next(n for n in root.iter("path") if n.get("stroke") == "#f3efef")
    x, y, length = map(float, re.match(r"M([\d.]+) ([\d.]+)h([\d.]+)", arrow.get("d")).groups())
    left, right = boxes
    assert abs((x - left[2]) - (right[0] - x - length)) <= 2
    assert abs(y - (min(left[1], right[1]) + max(left[3], right[3])) / 2) <= 1


def test_profile_stat_rows_have_equal_padding_between_rules():
    import re
    import xml.etree.ElementTree as ET
    from nonebot_plugin_osubot.draw.info_svg import _statistics

    root = ET.fromstring(f"<svg>{_statistics({'statistics': {}})}</svg>")
    rules = [float(m[1]) for n in root.iter("path") if (m := re.fullmatch(r"M56 ([\d.]+)H1066", n.get("d", "")))]
    labels = [
        float(next(n for n in root.iter("text") if n.text == label).get("y")) for label in ("游玩次数", "游玩时长")
    ]
    upper, middle, lower = rules
    assert abs((middle - upper) - (lower - middle)) <= 1
    assert abs((labels[0] - upper) - (labels[1] - middle)) <= 1


@pytest.mark.parametrize(
    ("rank", "percent", "history"),
    [(347614, 0.16, [347935, 347614]), (3, 0.00001, [3, 3]), (12345678, None, [])],
)
def test_profile_global_rank_uses_the_trend_endpoint_gradient(rank, percent, history):
    import xml.etree.ElementTree as ET
    from nonebot_plugin_osubot.draw.info_svg import build_info_svg
    from nonebot_plugin_osubot.draw.player_card import HISTORY_RANK

    stats = {"global_rank": rank, "global_rank_percent": percent}
    svg, _ = build_info_svg({"statistics": stats, "rank_history": history})
    nodes = ET.fromstring(svg).iter("{http://www.w3.org/2000/svg}text")
    gradients = [n.get("data-gradient-stops") for n in nodes if n.text == f"#{rank:,}"]
    assert gradients == [" ".join(HISTORY_RANK)] * (2 if history else 1)


@pytest.mark.parametrize(
    ("rank", "country_rank", "percent"), [(347614, 5462, 0.16), (12345678, 876543, None), (3, 2, 0.00001)]
)
def test_profile_ranks_align_with_their_headings_and_fit_between_dividers(rank, country_rank, percent):
    import xml.etree.ElementTree as ET
    from nonebot_plugin_osubot.draw.info_svg import build_info_svg
    from nonebot_plugin_osubot.draw.svg_render import font_for_text

    stats = {"global_rank": rank, "country_rank": country_rank, "global_rank_percent": percent}
    user = {"statistics": stats, "country_code": "CN", "rank_change": "(+12)", "country_rank_change": "(+4)"}
    root = ET.fromstring(build_info_svg(user)[0])
    for heading, labels, left, right in (
        ("全球排名", (f"#{rank:,}", "+12"), 432, 638),
        ("中国排名", (f"#{country_rank:,}", "+4"), 638, 839),
    ):
        title = next(n for n in root.iter() if n.tag.endswith("}text") and n.text == heading)
        assert title.get("text-anchor") == "start"
        assert float(title.get("x")) == left + 12
        for label in labels:
            node = next(n for n in root.iter() if n.tag.endswith("}text") and n.text == label)
            font = font_for_text(label, int(node.get("font-size")), font_kind=node.get("data-font"))
            assert node.get("text-anchor") == "start"
            assert node.get("x") == title.get("x")
            assert float(node.get("x")) + font.getbbox(label, anchor="ls")[2] <= right - 11


def test_profile_team_flag_sits_next_to_team_name():
    import xml.etree.ElementTree as ET
    from nonebot_plugin_osubot.draw.info_svg import build_info_svg

    flag = _image_uri("#ff00aa")
    user = {
        "id": 40020112,
        "country_code": "CN",
        "join_date": "2026-06-24",
        "team": {"name": "Carlotta", "flag_data": flag},
    }
    root = ET.fromstring(build_info_svg(user)[0])
    icon = next(n for n in root.iter() if n.tag.endswith("}image") and flag in n.attrib.values())
    name = next((n for n in root.iter() if n.text == "Carlotta"), None)
    assert name is not None
    assert 4 <= float(name.get("x")) - float(icon.get("x")) - float(icon.get("width")) <= 10
    assert abs(float(name.get("y")) - 8 - float(icon.get("y")) - float(icon.get("height")) / 2) <= 2
