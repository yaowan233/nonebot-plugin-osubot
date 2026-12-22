import re
import xml.etree.ElementTree as ElementTree
from types import SimpleNamespace

import pytest
from PIL import Image


def test_nominations_resolve_related_user_names():
    from nonebot_plugin_osubot.draw.map import _nominations_text

    payload = {
        "current_nominations": [{"user_id": 1}, {"user_id": 2}],
        "related_users": [
            {"id": 1, "username": "First"},
            {"id": 2, "username": "Second"},
        ],
    }

    assert _nominations_text(payload) == "First / Second"


def test_mania_conversion_uses_converted_objects_and_forced_keys():
    from nonebot_plugin_osubot.draw.map import _apply_ruleset_metadata

    mapinfo = SimpleNamespace()
    ruleset_map = SimpleNamespace(
        cs=7.0,
        ar=9.0,
        od=8.0,
        hp=6.0,
        bpm=180.0,
        n_objects=300,
        n_circles=220,
        n_holds=80,
    )

    result = _apply_ruleset_metadata(mapinfo, ruleset_map, 3, ["4K"])

    assert result.mode_int == 3
    assert result.mode == "mania"
    assert result.cs == 4
    assert result.count_circles == 220
    assert result.count_sliders == 80
    assert result.count_spinners == 0


def test_taiko_conversion_uses_converted_object_counts():
    from nonebot_plugin_osubot.draw.map import _apply_ruleset_metadata

    mapinfo = SimpleNamespace()
    ruleset_map = SimpleNamespace(
        cs=4.0,
        ar=9.0,
        od=8.0,
        hp=6.0,
        bpm=180.0,
        n_circles=296,
        n_sliders=4,
        n_spinners=0,
    )

    result = _apply_ruleset_metadata(mapinfo, ruleset_map, 1, [])

    assert result.mode_int == 1
    assert result.mode == "taiko"
    assert result.count_circles == 296
    assert result.count_sliders == 4
    assert result.count_spinners == 0


def test_map_rating_distribution_with_only_zeroes_does_not_divide_by_zero():
    """没有任何评分的谱面不应生成越界的占位评分柱。"""
    from nonebot_plugin_osubot.draw.map_svg import _map_rating_and_failures

    payload = {
        "set": {},
        "map": {
            "rating": None,
            "rating_votes": 0,
            "rating_distribution": [0] * 11,
            "fail_points": [],
        },
    }

    svg = _map_rating_and_failures(payload)

    assert "暂无评分" in svg
    assert 'width="6" height="2" rx="2" fill="#f6b923"' not in svg


def test_map_failure_distribution_with_only_zeroes_does_not_divide_by_zero():
    """失败位置分布全为零时应按无数据渲染。"""
    from nonebot_plugin_osubot.draw.map_svg import _map_rating_and_failures

    payload = {
        "set": {},
        "map": {
            "rating": None,
            "rating_votes": 0,
            "rating_distribution": [],
            "fail_points": [0] * 100,
        },
    }

    svg = _map_rating_and_failures(payload)

    assert "失败位置分布" in svg
    assert "暂无数据" in svg
    assert 'width="7" height="2" rx="2"' not in svg


def test_map_rating_bars_stay_inside_rating_column():
    """评分柱不应越过评分区右侧的分隔线。"""
    from nonebot_plugin_osubot.draw.map_svg import _map_rating_and_failures

    payload = {
        "set": {},
        "map": {
            "rating": 7.5,
            "rating_votes": 55,
            "rating_distribution": list(range(11)),
            "fail_points": [],
        },
    }

    svg = _map_rating_and_failures(payload)
    rating_bar_x = [
        int(value)
        for value in re.findall(
            r'<rect x="(\d+)" y="[^"]+" width="6" height="[^"]+" rx="2" fill="#f6b923"/>',
            svg,
        )
    ]

    assert len(rating_bar_x) == 10
    assert max(x + 6 for x in rating_bar_x) < 205


def test_map_param_name_does_not_overlap_long_key():
    """长参数名 KEYS 与中文说明之间应保留足够间距。"""
    from nonebot_plugin_osubot.draw.map_svg import _map_params

    svg = _map_params(
        {
            "map": {
                "stats": [
                    {
                        "key": "KEYS",
                        "name": "键位数",
                        "before": 4.0,
                        "after": 4.0,
                    }
                ]
            }
        }
    )
    labels = {node.text: float(node.get("x")) for node in ElementTree.fromstring(svg).iter("text")}
    assert labels["键位数"] - labels["KEYS"] >= 40


def test_mania_map_hero_shows_ln_ratio_as_fifth_metric():
    from nonebot_plugin_osubot.draw.map_svg import _map_hero

    beatmap = {
        "mode_int": 3,
        "version": "4K",
        "stars": 4.63,
        "original_stars": 4.63,
        "ss_pp": 238.8,
        "bpm": 132,
        "duration": "4:06",
        "max_combo": 2132,
        "objects": 200,
        "sliders": 75,
    }

    mania_svg = _map_hero({"map": beatmap})
    std_svg = _map_hero({"map": {**beatmap, "mode_int": 0}})

    assert ">LN占比</text>" in mania_svg
    assert ">37.5%</text>" in mania_svg
    assert mania_svg.count('data-role="map-quick-metric"') == 5
    assert "LN占比" not in std_svg
    assert std_svg.count('data-role="map-quick-metric"') == 4


@pytest.mark.parametrize(
    ("mode", "keys"),
    [
        (0, ["CS", "HP", "OD", "AR"]),
        (1, ["HP", "OD"]),
        (2, ["CS", "HP", "OD", "AR"]),
        (3, ["KEYS", "HP", "OD"]),
    ],
)
def test_map_attributes_follow_osu_ruleset_order(mode, keys):
    from nonebot_plugin_osubot.draw.map import _mode_stats

    original = SimpleNamespace(mode_int=mode, cs=4, ar=9, accuracy=8, drain=6)
    current = SimpleNamespace(mode_int=mode, cs=4, ar=10, accuracy=9, drain=6)
    stats = _mode_stats(original, current)
    assert [stat["key"] for stat in stats] == keys
    od = next(stat for stat in stats if stat["key"] == "OD")
    assert (od["before"], od["after"]) == (8, 9)


def test_rating_uses_the_ten_displayed_score_buckets():
    from nonebot_plugin_osubot.draw.map import _rating_payload

    ratings = [1] + [0] * 8 + [2]
    assert _rating_payload({"ratings": [50, *ratings]}) == (7.0, 3, ratings)
    assert _rating_payload({"ratings": ratings}) == (7.0, 3, ratings)
    assert _rating_payload({"ratings": [50] + [0] * 10}) == (None, 0, [0] * 10)


async def test_mixed_set_converts_compatible_difficulties_without_reordering(monkeypatch):
    from nonebot_plugin_osubot.draw import map as map_draw
    from nonebot_plugin_osubot.draw.map_svg import MODE_GLYPHS, build_map_svg

    original = SimpleNamespace(
        id=2567890,
        beatmapset_id=1234567,
        mode_int=0,
        version="Guest's Extra",
        difficulty_rating=6.5,
        owners=[SimpleNamespace(username="Guest")],
    )
    # Even a partial /beatmapsets result should include the selected map.
    others = [
        {"id": i, "version": f"Diff {i}", "mode_int": 3 if i == 8 else 0, "difficulty_rating": i}
        for i in (8, 3, 6, 4, 2, 1, 5)
    ]
    others[0]["owners"] = [{"username": "Co-author"}]
    calls = []

    async def ensure(set_id, bid, checksum):
        calls.append((set_id, bid))
        return bid

    monkeypatch.setattr(map_draw, "ensure_osu_file", ensure)
    monkeypatch.setattr(map_draw, "cal_map_stars", lambda bid, mode, mods: bid + mode / 10)
    difficulties = await map_draw._resolve_difficulties(
        original, {"beatmaps": others}, {"original_stars": 9.0, "stars": 9.0}, [], 1
    )
    assert [d["id"] for d in difficulties] == [1, 2, 3, 4, 5, 6, original.id, 8]
    assert sorted(calls) == [(1234567, 4), (1234567, 5), (1234567, 6)]
    assert [d["stars"] for d in difficulties[-5:]] == [4.1, 5.1, 6.1, 9, 8]
    assert [d["mode"] for d in difficulties[-5:]] == [1, 1, 1, 1, 3]
    payload = {
        "set": {"id": 1234567, "title": "Song", "creator": "Host", "plays": 12345678, "favourites": 32100},
        "map": {
            "id": original.id,
            "mode_int": 1,
            "converted": True,
            "owners": ["Guest"],
            "stars": 9,
            "version": original.version,
        },
        "difficulties": difficulties,
    }
    svg, _ = build_map_svg(payload)
    root = ElementTree.fromstring(svg)
    tabs = root.findall('.//*[@data-role="difficulty-tab"]')
    assert len(tabs) == 5
    selected = [tab for tab in tabs if tab.get("data-selected") == "true"]
    assert len(selected) == 1
    assert {"9.00", original.version, MODE_GLYPHS[1], "Guest"} <= set(selected[0].itertext())
    assert {MODE_GLYPHS[3], "BID 8", "Co-author"} <= set(tabs[-1].itertext())
    assert "转谱" in svg
    assert "原谱星级" not in svg
    assert "BID 2567890" in svg
    assert "SID 1234567" in svg
    assert "难度作者" in svg
    assert "太鼓模式  ·  TAIKO" in svg


async def test_map_calculates_only_visible_siblings_and_marks_individual_fallback(monkeypatch):
    from nonebot_plugin_osubot.draw import map as map_draw
    from nonebot_plugin_osubot.draw.map_svg import build_map_svg, difficulty_window

    original = SimpleNamespace(id=5, mode_int=0, beatmapset_id=888)
    beatmaps = [{"id": i, "mode_int": 0, "checksum": f"rev-{i}", "difficulty_rating": i} for i in range(9, 0, -1)]
    downloads = []
    calculations = []

    async def ensure(set_id, bid, checksum):
        downloads.append((set_id, bid, checksum))
        if bid == 4:
            raise TimeoutError
        return bid

    def calculate(bid, mode, mods):
        calculations.append((bid, mode, mods))
        if bid == 7:
            raise ValueError("unsupported difficulty")
        return bid + 1.25

    monkeypatch.setattr(map_draw, "ensure_osu_file", ensure)
    monkeypatch.setattr(map_draw, "cal_map_stars", calculate)
    mods = ["HD", "HR"]
    performance = {"stars": 7.78, "original_stars": 5}
    difficulties = await map_draw._resolve_difficulties(original, {"beatmaps": beatmaps}, performance, mods, None)
    active, visible = difficulty_window(difficulties)
    assert active == 4
    assert sorted(downloads) == [(888, bid, f"rev-{bid}") for bid in (3, 4, 6, 7)]
    assert sorted(calculations) == [(bid, 0, mods) for bid in (3, 6, 7)]
    assert [item["stars"] for item in visible] == [4.25, 4.0, 7.78, 7.25, 7.0]
    assert [item["id"] for item in visible if item.get("fallback")] == [4, 7]
    svg, _ = build_map_svg({"set": {}, "map": {**performance, "mods": mods}, "difficulties": difficulties})
    root = ElementTree.fromstring(svg)
    tabs = root.findall('.//*[@data-role="difficulty-tab"]')
    assert ["原谱" in set(tab.itertext()) for tab in tabs] == [False, True, False, False, True]
    assert "7.78" in set(tabs[2].itertext())
    assert "4.25" in set(tabs[0].itertext())

    downloads.clear()
    unmodded = await map_draw._resolve_difficulties(
        original, {"beatmaps": beatmaps}, {"stars": 5.01, "original_stars": 5.01}, [], None
    )
    assert not downloads
    assert unmodded[active]["stars"] == 5.01


def test_difficulty_bid_sits_beside_the_rating_and_owners_get_the_next_line():
    from nonebot_plugin_osubot.draw.map_svg import build_map_svg
    from nonebot_plugin_osubot.draw.svg_render import text_width

    owners = ["[Hiiro Sakaki]", "Xenok"]
    difficulties = [
        {"id": 12345678 + i, "stars": sr, "current": i == 1, "owners": owners if i < 4 else [], "fallback": i == 2}
        for i, sr in enumerate((8.87, 12.14, 11.45, 9.18, 12.42))
    ]
    svg, _ = build_map_svg({"set": {}, "map": {"stars": 12.14}, "difficulties": difficulties})
    tabs = ElementTree.fromstring(svg).findall('.//*[@data-role="difficulty-tab"]')
    assert len(tabs) == 5
    offsets = []
    for i, tab in enumerate(tabs):
        badge = tab.find('.//*[@data-role="star-pill"]')
        bid = tab.find('.//*[@data-role="difficulty-bid"]')
        credit = tab.find('.//*[@data-role="difficulty-owners"]')
        x = float(badge.get("x"))
        offset = float(bid.get("x")) - x
        assert bid.text == f"BID {12345678 + i}"
        assert float(badge.get("y")) < float(bid.get("y")) < float(badge.get("y")) + float(badge.get("height"))
        assert offset > float(badge.get("width"))
        assert offset + text_width(bid.text, int(bid.get("font-size")), font_kind="torus") < 300
        if difficulties[i]["fallback"]:
            note = next(node for node in tab.findall("{*}text") if node.text == "原谱")
            assert float(note.get("x")) + text_width("原谱", 18, font_kind="torus") < float(bid.get("x"))
        else:
            offsets.append(offset)
        if difficulties[i]["owners"]:
            assert credit.text == " / ".join(owners)
            assert float(credit.get("y")) > float(bid.get("y"))
        else:
            assert credit is None
    assert offsets == pytest.approx([offsets[0]] * len(offsets))


@pytest.mark.parametrize(("active", "start"), [(0, 0), (4, 2), (8, 4)])
def test_map_carousel_keeps_the_selected_difficulty_in_view(active, start):
    from nonebot_plugin_osubot.draw.map_svg import build_map_svg

    difficulties = [{"version": f"Level {i}", "stars": i + 1, "current": i == active} for i in range(9)]
    svg, _ = build_map_svg(
        {
            "set": {"title": "Song"},
            "map": {"version": f"Level {active}", "stars": 12.14, "mods": ["HD", "DT"]},
            "difficulties": difficulties,
        }
    )
    root = ElementTree.fromstring(svg)
    tabs = root.findall('.//*[@data-role="difficulty-tab"]')
    names = [tab.findall("{*}text")[1] for tab in tabs]
    assert [name.text for name in names] == [f"Level {i}" for i in range(start, start + 5)]
    positions = [float(name.get("x")) for name in names]
    assert all(b - a >= 320 for a, b in zip(positions, positions[1:]))
    assert len({name.get("y") for name in names}) == 1
    selected = active - start
    assert [i for i, tab in enumerate(tabs) if tab.get("data-selected") == "true"] == [selected]
    assert "12.14" in set(tabs[selected].itertext())
    for tab in tabs:
        assert len(tab.findall('.//*[@data-role="star-pill"]')) == 1
        assert list(tab.itertext()).count("★") == 1
        assert not tab.findall("{*}path")
    current = root.find('.//*[@data-role="current-difficulty"]')
    assert "12.14" in set(current.itertext())
    for i in (selected - 1, selected + 1):
        if 0 <= i < len(tabs):
            assert names[selected].get("fill") != names[i].get("fill")
            assert float(names[selected].get("font-size")) > float(names[i].get("font-size"))


def test_scenario_keeps_all_points_and_highlights_late_target_even_if_pp_is_zero():
    from nonebot_plugin_osubot.draw.map_svg import build_map_svg

    points = [{"accuracy": acc, "pp": 0, "selected": acc == 99.65} for acc in (92, 94, 96, 98, 99, 99.65, 100)]
    svg, _ = build_map_svg(
        {
            "set": {},
            "map": {"ss_pp": 124.5},
            "scenario": {"label": "99.65% · 2 miss · lazer", "pp": 0, "stars": 3.4, "points": points},
        }
    )
    root = ElementTree.fromstring(svg)
    rendered = root.findall('.//*[@data-role="scenario-point"]')
    assert len(rendered) == 7
    positions = [float(point.find("{*}text").get("x")) for point in rendered]
    assert all(b - a >= 118 for a, b in zip(positions, positions[1:]))
    assert [i for i, node in enumerate(rendered) if node.get("data-selected") == "true"] == [5]
    assert "99.65%" in set(rendered[5].itertext())
    assert "100%" in set(rendered[6].itertext())
    assert "SS  124.5 pp" in svg


def test_map_shows_difficulties_above_the_attribute_and_pp_columns():
    from nonebot_plugin_osubot.draw.map_svg import MAP_HEIGHT, build_map_svg

    keys = ("CS", "HP", "OD", "AR")
    payload = {
        "set": {"id": 101, "title": "Song", "tags": ["test-tag"], "source": "Demo", "nominations": "Example"},
        "map": {
            "id": 1234,
            "stats": [{"key": key, "name": key.lower(), "before": 7, "after": 8} for key in keys],
            "pp_matrix": [{"accuracy": acc, "pp": acc * 2, "selected": acc == 100} for acc in (90, 95, 98, 99, 100)],
            "rating": 9.5,
            "rating_votes": 2,
            "rating_distribution": [0] * 8 + [1, 1],
            "fail_points": [0, 2, 3],
            "ss_pp": 200,
        },
        "difficulties": [{"current": True, "stars": 8}, {"version": "Other", "stars": 9}],
    }
    svg, height = build_map_svg(payload)
    root = ElementTree.fromstring(svg)
    labels = {node.text: node for node in root.findall(".//{*}text")}
    assert height == MAP_HEIGHT
    assert {
        "同组难度",
        "Other",
        "9.50",
        "玩家评价",
        "物件构成",
        "失败位置分布",
        "Demo",
        "Example",
        "test-tag",
    } <= labels.keys()
    assert float(labels["Other"].get("y")) < float(labels["谱面属性"].get("y"))
    assert float(labels["SS 表现值"].get("y")) < float(labels["同组难度"].get("y"))
    assert labels["谱面属性"].get("y") == labels["表现分预估"].get("y")
    assert "原谱星级" not in labels
    assert len({labels[key].get("x") for key in keys}) == 1
    positions = [float(labels[key].get("y")) for key in keys]
    assert all(b - a >= 90 for a, b in zip(positions, positions[1:]))
    points = root.findall('.//*[@data-role="scenario-point"]')
    assert len(points) == 5
    assert all(len(point.findall("{*}text")) == 2 for point in points)
    assert all(
        float(node.get("x")) < float(labels["AR"].get("x")) for point in points for node in point.findall("{*}text")
    )
    assert float(labels["物件构成"].get("y")) - float(labels["95%"].get("y")) >= 120


def test_map_target_keeps_difficulty_and_community_details():
    from nonebot_plugin_osubot.draw.map_svg import MAP_HEIGHT, build_map_svg

    points = [{"accuracy": acc, "pp": acc * 5, "selected": acc == 98} for acc in (92, 94, 96, 98, 99, 99.5, 100)]
    payload = {
        "set": {"id": 456, "title": "Song", "creator": "Mapper", "tags": ["test-tag"]},
        "map": {
            "id": 12345,
            "mode_int": 3,
            "converted": True,
            "version": "Extra",
            "owners": ["Mapper", "Guest"],
            "sliders": 75,
            "objects": 200,
            "stats": [{"key": "OD", "name": "判定难度", "before": 8, "after": 9}],
        },
        "scenario": {"label": "98% · 1 miss", "pp": 490, "points": points},
        "difficulties": [{"current": True, "stars": 8}, {"stars": 9}],
    }
    svg, height = build_map_svg(payload)
    root = ElementTree.fromstring(svg)
    labels = [node.text for node in root.findall(".//{*}text")]
    assert height == MAP_HEIGHT
    assert {
        "Song",
        "Extra",
        "osu!",
        "键盘模式  ·  MANIA",
        "转谱   BID 12345    /    SID 456",
        "OD",
        "8.0 →",
        "9.0",
        "37.5% LN占比",
    } <= set(labels)
    assert labels.count("490.0") == 2
    assert "98% · 1 miss" in labels
    assert "Mapper / Guest" in labels
    assert len(root.findall('.//*[@data-role="scenario-point"]')) == len(points)
    assert len(root.findall('.//*[@data-role="scenario-point"][@data-selected="true"]')) == 1
    assert {"test-tag", "同组难度", "判定难度", "玩家评价", "失败位置分布", "物件构成"} <= set(labels)


def test_larger_map_cover_allows_two_line_titles_difficulties_and_credits():
    from nonebot_plugin_osubot.draw.map_svg import build_map_svg

    title = "Luminous dreams (Long version) in an endless journey around the earth"
    version = "Another difficulty with a very long name"
    owners = ["An Elegant Name", "Second Mapper"]
    svg, _ = build_map_svg(
        {
            "set": {"title": title, "creator": "user_with_a_name"},
            "map": {"version": version, "mods": ["HD", "HR", "DT", "FL"], "owners": owners},
        }
    )
    root = ElementTree.fromstring(svg)
    header = " ".join(node.text or "" for node in root.findall(".//{*}text") if float(node.get("y")) < 792)
    assert title in header
    assert version in header
    assert " / ".join(owners) in header


async def test_map_jpeg_handles_long_tags_without_changing_the_cover_crop(tmp_path):
    from nonebot_plugin_osubot.draw.map_svg import MAP_WIDTH, MAP_HEIGHT, build_map_svg, render_map_svg
    from nonebot_plugin_osubot.draw.svg_render import file_data_uri, text_width

    path = tmp_path / "header.png"
    with Image.new("RGB", (180, 180), "red") as cover:
        cover.paste("blue", (0, 70, 180, 110))
        cover.save(path)
    payload = {
        "set": {"title": "霧の中 & Beyond " * 9, "cover": file_data_uri(path), "tags": ["tag"] * 90 + ["last-tag"]},
        "map": {"version": "Extra <guest> " * 12, "mods": ["HD", "HR", "DT"]},
        "difficulties": [{"current": True, "stars": 8}],
    }
    svg, height = build_map_svg(payload)
    root = ElementTree.fromstring(svg)
    assert height > MAP_HEIGHT
    assert "last-tag" in svg
    assert 'data-role="difficulty-tab"' not in svg
    assert len(root.findall(".//{*}image")) == 4
    artwork = root.find(".//{*}image")
    assert root.get("data-artwork-align") == "right"
    assert root.get("data-font") == "torus"
    assert (artwork.get("width"), artwork.get("height")) == (str(MAP_WIDTH), "1064")
    assert {"HD", "HR", "DT"} <= set(root.itertext())
    for node in root.findall(".//{*}text"):
        if node.get("text-anchor") == "start":
            width = text_width(
                node.text or "", int(node.get("font-size")), font_kind=node.get("data-font", root.get("data-font"))
            )
            assert float(node.get("x")) + width <= MAP_WIDTH
        assert float(node.get("y")) < height
    with Image.open(await render_map_svg(payload)) as rendered:
        assert rendered.size == (MAP_WIDTH, height)
        assert rendered.format == "JPEG"
        # The artwork fills the right edge. Only the reading column and stats band are shaded.
        for x in (1080, MAP_WIDTH - 2):
            r, _, b = rendered.getpixel((x, 520))
            assert b > 150
            assert r < 25
            assert rendered.getpixel((x, 290))[0] > 150
        assert max(rendered.getpixel((12, 520))) < 50
        assert max(rendered.getpixel((MAP_WIDTH - 2, 1080))) < 60


def test_map_community_tags_follow_current_difficulty_and_skip_unknown_ids():
    from nonebot_plugin_osubot.draw.map import _community_tags
    from nonebot_plugin_osubot.draw.map_svg import MAP_HEIGHT, build_map_svg

    data = {
        "related_tags": [
            {"id": 1, "name": "skillset/alt"},
            {"id": 2, "name": "streams/flow aim"},
            {"id": 3, "name": "tech/aim control"},
        ],
        "beatmaps": [
            {"id": 123, "top_tag_ids": [{"tag_id": 3, "count": 10}]},
            {"id": 345, "top_tag_ids": [{"tag_id": 1, "count": 1}, {"tag_id": 2, "count": 2}, {"tag_id": 99}]},
        ],
    }
    tags = _community_tags(data, 345)
    assert tags == ["flow aim", "alt"]
    assert _community_tags(data, 999) == []
    assert _community_tags({}, 345) == []
    svg, height = build_map_svg(
        {
            "set": {
                "title": "OOPARTS",
                "title_unicode": "ΩΩPARTS",
                "artist": "Camellia",
                "artist_unicode": "かめりあ",
                "community_tags": tags,
                "tags": ["mapper-tag"],
            },
            "map": {"id": 345, "lazer_only": True},
        }
    )
    assert height > MAP_HEIGHT
    for value in ("ΩΩPARTS", "OOPARTS", "Camellia", "かめりあ", "lazer only", "玩家标签", "mapper-tag"):
        assert value in svg
    assert "aim control" not in svg


def test_failure_and_exit_histograms_preserve_actual_pass_rate_and_failure_peak():
    from nonebot_plugin_osubot.draw.map_svg import build_map_svg

    beatmap = {"plays": 100, "passes": 10, "fail_points": [20, 0], "exit_points": [1, 50]}
    svg, _ = build_map_svg({"map": beatmap, "set": {}})
    root = ElementTree.fromstring(svg)
    assert {"通过率   10.0%", "失败  20", "退出  51", "失败峰值  25%"} <= set(root.itertext())
    bars = root.findall('.//*[@data-role="failure-bars"]/{*}rect')
    assert len(bars) == 3
    assert bars[0].get("x") == bars[1].get("x")
    assert bars[0].get("fill") != bars[1].get("fill")
    assert float(bars[1].get("y")) + float(bars[1].get("height")) == pytest.approx(float(bars[0].get("y")), abs=0.02)
    beatmap["fail_points"] = []
    svg, _ = build_map_svg({"map": beatmap, "set": {}})
    assert "退出峰值  75%" in svg
    assert "失败峰值" not in svg


def test_map_attributes_use_clock_adjusted_ruleset_windows():
    from nonebot_plugin_osubot.draw.map import _mode_stats

    original = SimpleNamespace(cs=4, ar=9, accuracy=8, drain=6, bpm=180)
    current = SimpleNamespace(mode_int=0, cs=4, ar=10, accuracy=9, drain=6, bpm=270)
    attributes = SimpleNamespace(radius=36.5, preempt_ms=600, great_window_ms=31.5)
    stats = _mode_stats(original, current, attributes)
    assert [stat.get("detail") for stat in stats] == ["36.5 px", None, "±21.0 ms", "400 ms"]


def test_map_uses_requested_components_instead_of_ss_for_target():
    from nonebot_plugin_osubot.draw.map_svg import build_map_svg

    payload = {
        "map": {"pp_components": {"aim": 300, "speed": 50, "accuracy": 101}, "bpm": 200, "mods": ["FL"]},
        "set": {},
        "scenario": {
            "label": "96% · 1 miss · stable",
            "points": [],
            "pp": 420,
            "pp_components": {"aim": 201, "speed": 33, "accuracy": 56, "reading": 26, "flashlight": 62},
        },
    }
    svg, _ = build_map_svg(payload)
    root = ElementTree.fromstring(svg)
    assert {"瞄准  201", "速度  33", "判定  56", "读图  26", "手电  62", "300 ms/拍"} <= set(root.itertext())
    assert "瞄准  300" not in svg
    assert len(root.findall('.//*[@data-role="pp-share"]')) == 5
    payload.pop("scenario")
    svg, _ = build_map_svg(payload)
    assert "瞄准  300" in svg
    assert "读图" not in svg
    assert "手电" not in svg


@pytest.mark.parametrize("mods", [[], ["DT"]])
def test_map_calculation_reuses_unmodified_attributes(tmp_path, monkeypatch, mods):
    from unittest.mock import Mock
    import nonebot_plugin_osubot.draw.map as module

    path = tmp_path / "1.osu"
    attributes = Mock(side_effect=["original", "modded"])
    monkeypatch.setattr(module, "_ruleset_map", attributes)
    monkeypatch.setattr(module, "_performance_payload", lambda *args: ({"stars": 5}, {}))
    original, current, performance, _ = module._calculate_map(path, 0, mods)
    assert original == "original"
    assert current == ("modded" if mods else "original")
    assert attributes.call_count == (2 if mods else 1)
    assert performance["stars"] == 5


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["score", "map"])
async def test_score_and_map_reuse_mapper_avatar(tmp_path, monkeypatch, first):
    from io import BytesIO
    from unittest.mock import AsyncMock
    from nonebot_plugin_osubot.draw import map_render, score

    avatar = BytesIO()
    Image.new("RGBA", (80, 80), "blue").save(avatar, "PNG")
    avatar.seek(0)
    download = AsyncMock(return_value=avatar)
    for module in (map_render, score):
        monkeypatch.setattr(module, "user_cache_path", tmp_path)
        monkeypatch.setattr(module, "get_projectimg", download)

    draws = (score._owner_avatar_data, map_render.cached_avatar_data_uri)
    for draw in draws if first == "score" else reversed(draws):
        assert (await draw(42)).startswith("data:image/")
    download.assert_awaited_once_with("https://a.ppy.sh/42")


@pytest.mark.asyncio
async def test_slow_map_background_uses_official_cover_without_overwriting_full_image(tmp_path, monkeypatch):
    import asyncio
    from io import BytesIO
    from unittest.mock import AsyncMock
    from nonebot_plugin_osubot.draw import map_render

    stopped = asyncio.Event()

    async def stalled(*args):
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    cover = BytesIO()
    Image.new("RGB", (80, 40), "blue").save(cover, "JPEG")
    cover.seek(0)
    monkeypatch.setattr(map_render, "map_path", tmp_path)
    monkeypatch.setattr(map_render, "get_bg", stalled)
    monkeypatch.setattr(map_render, "get_projectimg", AsyncMock(return_value=cover))
    # Exercise the real fallback delay, including the case where the mirror never replies.
    uri = await asyncio.wait_for(map_render.beatmap_background_data_uri(2, 3, "https://example.org/cover"), 1)
    assert uri.startswith("data:image/jpeg")
    assert stopped.is_set()
    assert not (tmp_path / "3" / "2.render-background.jpg").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("revised", [False, True])
async def test_score_cover_returns_early_and_keeps_only_current_full_background(tmp_path, monkeypatch, revised):
    import asyncio
    import os
    from io import BytesIO
    from unittest.mock import AsyncMock
    from nonebot_plugin_osubot.draw import map_render, score
    from nonebot_plugin_osubot.info import bg

    release = asyncio.Event()
    original = BytesIO()
    Image.new("RGB", (64, 64), "green").save(original, "JPEG")

    async def fetch(map_id, set_id, name, *, named_only=False):
        if named_only:
            return None
        await release.wait()
        return original

    root = tmp_path / "3"
    root.mkdir()
    osu = root / "2.osu"
    cover = AsyncMock(return_value="official-cover")
    monkeypatch.setattr(bg, "map_path", tmp_path)
    monkeypatch.setattr(bg, "get_map_bg", fetch)
    monkeypatch.setattr(map_render, "_COVER_DELAY", 0)
    monkeypatch.setattr(map_render, "remote_image_data_uri", cover)
    async with bg.prefetch_background(2, 3) as prefetch:
        osu.write_text('0,0,"full.jpg",0,0', encoding="utf8")
        assert await asyncio.wait_for(score._cover_data_uri(2, 3, prefetch), 1) == "official-cover"
    try:
        assert not (root / "full.jpg").exists()
        assert await asyncio.wait_for(score._cover_data_uri(2, 3), 1) == "official-cover"
        cover.assert_awaited_once()
        if revised:
            os.utime(osu, (1, 1))
    finally:
        release.set()
        await asyncio.gather(*(task for task, _ in map_render._background_tasks.values()))
    assert not map_render._background_tasks
    if revised:
        assert not (root / "full.jpg").exists()
    else:
        assert (root / "full.jpg").read_bytes() == original.getvalue()
        assert (await score._cover_data_uri(2, 3)).startswith("data:image/jpeg")
        cover.assert_awaited_once()


@pytest.mark.asyncio
async def test_background_keeps_original_when_delayed_cover_fails(monkeypatch):
    import asyncio
    from nonebot_plugin_osubot.draw import map_render

    attempted = asyncio.Event()
    image = Image.new("RGB", (32, 16), "blue")

    async def original(*args):
        await attempted.wait()
        return image

    async def unavailable(url):
        attempted.set()
        raise OSError("offline")

    monkeypatch.setattr(map_render, "_COVER_DELAY", 0)
    monkeypatch.setattr(map_render, "get_bg", original)
    monkeypatch.setattr(map_render, "remote_image_data_uri", unavailable)
    assert await asyncio.wait_for(map_render.card_background(2, 3, "cover"), 1) is image
    image.close()


@pytest.mark.asyncio
async def test_cached_full_background_never_requests_a_cover(monkeypatch):
    from unittest.mock import AsyncMock
    from nonebot_plugin_osubot.draw import map_render

    image = Image.new("RGB", (32, 16), "blue")
    cover = AsyncMock()
    monkeypatch.setattr(map_render, "get_bg", AsyncMock(return_value=image))
    monkeypatch.setattr(map_render, "remote_image_data_uri", cover)
    assert await map_render.card_background(2, 3, "cover") is image
    cover.assert_not_awaited()
    image.close()


@pytest.mark.asyncio
async def test_unavailable_mapper_portrait_does_not_fail_map_card(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock
    from nonebot_plugin_osubot.draw import map_render

    monkeypatch.setattr(map_render, "user_cache_path", tmp_path)
    monkeypatch.setattr(map_render, "get_projectimg", AsyncMock(side_effect=TimeoutError("slow avatar")))
    assert await map_render.cached_avatar_data_uri(12) is None
    assert not (tmp_path / "12" / "mapper_avatar.jpg").exists()
