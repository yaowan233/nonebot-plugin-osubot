import asyncio
import statistics
import time
import xml.etree.ElementTree as ElementTree
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor

from PIL import Image
import pytest


def test_fit_text_shrinks_long_labels():
    from nonebot_plugin_osubot.draw.svg_render import fit_text

    assert fit_text("short", 500, 54, 30) == 54
    assert fit_text("A very long beatmap title that cannot fit the slot", 300, 54, 30) < 54


def test_score_svg_long_metadata_stays_inside_its_slots():
    from nonebot_plugin_osubot.draw.score_svg import _render_identity, _render_map_strip
    from nonebot_plugin_osubot.draw.svg_render import text_width

    title = "Denial // Rebirth " * 8
    artist = "Crystal Lake and an Extremely Long Featured Artist Name"
    version = "Emptiness Within Finally Yielding to a Fierce New Vision"
    team_name = "Furry Gaming International Championship Division"
    map_data = {"title": title, "artist": artist, "version": version, "stars": "14.76"}
    map_root = ElementTree.fromstring(f"<svg>{_render_map_strip(map_data)}</svg>")

    def by_role(role, tag="text"):
        return next(node for node in map_root.iter(tag) if node.attrib.get("data-role") == role)

    title_node, artist_node, version_node = by_role("map-title"), by_role("map-artist"), by_role("map-version")
    for node, width in ((title_node, 1140), (artist_node, 960), (version_node, 665)):
        assert text_width(node.text, int(node.attrib["font-size"]), font_kind=node.get("data-font", "torus")) <= width
    assert (title_node.text or "").endswith("…")
    star = by_role("star-pill", "rect")
    assert float(star.attrib["x"]) > float(version_node.attrib["x"]) + text_width(
        version_node.text, 24, font_kind="torus"
    )

    identity = ElementTree.fromstring(
        f"<svg>{_render_identity({'username': 'KayotoRahn', 'team': {'name': team_name * 5}})}</svg>"
    )
    meta = next(node for node in identity.iter("text") if node.get("data-role") == "player-meta")
    assert meta.text.endswith("…")
    assert text_width(meta.text, int(meta.get("font-size")), font_kind="torus") <= 940


def test_render_svg_jpeg_uses_requested_size():
    from nonebot_plugin_osubot.draw.svg_render import FONT_FAMILY, render_svg_jpeg

    result = render_svg_jpeg(
        '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180">'
        '<rect width="320" height="180" fill="#111925"/>'
        f'<text x="20" y="60" font-family="{FONT_FAMILY}" font-size="24" fill="white">中文 yg</text>'
        "</svg>",
        width=320,
        height=180,
    )

    assert isinstance(result, BytesIO)
    with Image.open(result) as image:
        assert image.format == "JPEG"
        assert image.size == (320, 180)
        assert image.convert("L").getextrema()[1] > 100


def test_render_svg_jpeg_composites_external_background():
    import base64

    from nonebot_plugin_osubot.draw.svg_render import render_svg_jpeg

    source = BytesIO()
    Image.new("RGB", (80, 80), "#2468a0").save(source, "JPEG")
    background = f"data:image/jpeg;base64,{base64.b64encode(source.getvalue()).decode()}"
    result = render_svg_jpeg(
        '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80">'
        '<rect x="20" y="20" width="40" height="40" fill="#ff4060"/>'
        "</svg>",
        width=80,
        height=80,
        background_data_uri=background,
    )

    with Image.open(result) as image:
        assert image.getpixel((5, 5))[2] > image.getpixel((5, 5))[0]
        assert image.getpixel((40, 40))[0] > image.getpixel((40, 40))[2]


def test_player_card_secondary_ink_blends_with_the_cover():
    from nonebot_plugin_osubot.draw.svg_render import render_svg_jpeg

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="74" data-font="torus">'
        '<rect width="120" height="74" fill="#063044"/>'
        '<text x="5" y="60" font-size="57" data-font="torus-bold" fill="white" opacity=".64">M</text></svg>'
    )
    with Image.open(render_svg_jpeg(svg, width=120, height=74, quality=100)) as im:
        peak = max(im.convert("RGB").getdata(), key=sum)
        assert all(abs(actual - expected) <= 5 for actual, expected in zip(peak, (165, 180, 188)))


def test_thumbnail_data_uri_merges_concurrent_generation(tmp_path):
    from nonebot_plugin_osubot.draw.svg_render import thumbnail_data_uri

    source = tmp_path / "cover.jpg"
    Image.new("RGB", (900, 250), "#345678").save(source, "JPEG")
    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(lambda _index: thumbnail_data_uri(source, max_width=320, max_height=180), range(8)))

    assert len(set(results)) == 1
    assert (tmp_path / "cover.card-320x180-q84.jpg").exists()


@pytest.mark.asyncio
@pytest.mark.asyncio
async def test_native_score_renderer_preserves_text_and_bundled_images():
    from nonebot_plugin_osubot.draw.score_svg import build_score_svg, render_score_svg
    from nonebot_plugin_osubot.draw.score import _png_file_data_uri
    from nonebot_plugin_osubot.draw.static import osufile

    cover = Image.new("RGB", (640, 360), "#244466")
    avatar = Image.new("RGBA", (64, 64), "#44ddaa")
    cover_io = BytesIO()
    avatar_io = BytesIO()
    cover.save(cover_io, "JPEG")
    avatar.save(avatar_io, "PNG")
    import base64

    data_uri = lambda mime, raw: f"data:image/{mime};base64,{base64.b64encode(raw).decode()}"
    data = {
        "title": "中文 Test",
        "artist": "Artist",
        "version": "Insane",
        "cover": data_uri("jpeg", cover_io.getvalue()),
        "avatar": data_uri("png", avatar_io.getvalue()),
        "rank_image": _png_file_data_uri(osufile / "ranking" / "legacy-ranking-S@2x.png"),
        "mods": [
            {"name": "DT", "speed_change": "1.30×"},
            {"name": "HD", "speed_change": None},
            {"name": "NM", "speed_change": None},
        ],
        "owners": [],
        "judgements": [],
        "dimensions": [],
        "pp_components": [],
        "pp_targets": [],
        "stars": "5.00",
        "score": "1,234,567",
    }

    svg = build_score_svg(data)
    assert ">DT 1.30×</text>" in svg
    assert ">HD</text>" in svg
    assert ">NM</text>" not in svg
    assert ">暂无判定数据</text>" in svg
    assert all(label not in svg for label in ("谱面属性", "表现分构成", "PP 推演", "准确率推演"))
    assert data["rank_image"] in svg  # Older serialised payloads still carry the grade artwork.
    result = await render_score_svg(data)
    with Image.open(result) as image:
        assert image.format == "JPEG"
        assert image.size == (1440, 900)
        # Artwork reaches the open right-hand side, well beyond the metadata block.
        r, g, b = image.getpixel((1350, 170))
        assert r < g < b
        assert image.crop((55, 300, 110, 360)).getchannel("G").getextrema()[1] > 140


@pytest.mark.asyncio
async def test_score_reuses_only_identical_renders_with_independent_streams(monkeypatch):
    from nonebot_plugin_osubot.draw import score_svg

    monkeypatch.setattr(score_svg, "_score_jpegs", {})
    calls = []

    async def render(svg, **kwargs):
        calls.append((svg, kwargs["background_data_uri"]))
        await asyncio.sleep(0)
        return BytesIO(str(len(calls)).encode())

    monkeypatch.setattr(score_svg, "render_svg_jpeg_async", render)
    data = {"title": "Cache test", "global_rank": 25, "dimensions": [], "cover": "cover-A"}
    first, second = await asyncio.gather(score_svg.render_score_svg(data), score_svg.render_score_svg(data))
    assert first.read() == b"1"
    first.close()
    assert second.read() == b"1"
    assert (await score_svg.render_score_svg(dict(data))).read() == b"1"
    assert (await score_svg.render_score_svg(dict(data, global_rank=24))).read() == b"2"
    assert (await score_svg.render_score_svg(dict(data, cover="cover-B"))).read() == b"3"
    assert calls[0][0] == calls[2][0]
    assert calls[0][0] != calls[1][0]
    assert not score_svg._render_locks


@pytest.mark.asyncio
async def test_score_failed_or_oversized_render_does_not_stay_cached(monkeypatch):
    from unittest.mock import AsyncMock

    from nonebot_plugin_osubot.draw import score_svg

    monkeypatch.setattr(score_svg, "_score_jpegs", {})
    data = {"title": "Retry test", "dimensions": []}
    large = BytesIO(b"x" * (1024 * 1024 + 1))
    render = AsyncMock(side_effect=[RuntimeError("failed"), large, BytesIO(b"ok")])
    monkeypatch.setattr(score_svg, "render_svg_jpeg_async", render)
    with pytest.raises(RuntimeError, match="failed"):
        await score_svg.render_score_svg(data)
    assert (await score_svg.render_score_svg(data)).getvalue() == large.getvalue()
    assert (await score_svg.render_score_svg(data)).read() == b"ok"


def test_mania_score_judgements_show_yellow_rainbow_ratio():
    from nonebot_plugin_osubot.draw.score_svg import _render_judgements

    mania_svg = _render_judgements(
        {
            "ratio": "12.5 : 1",
            "judge_cols": 3,
            "judgements": [
                {"label": "MAX", "value": 1250, "display": "1,250"},
                {"label": "300", "value": 100, "display": "100"},
            ],
        }
    )

    assert ">MAX</text>" in mania_svg
    assert ">300</text>" in mania_svg
    assert 'data-role="mania-ratio"' in mania_svg
    assert ">黄彩比 12.5 : 1</text>" in mania_svg
    assert 'data-role="mania-ratio"' not in _render_judgements({"ratio": None})


def test_mania_score_map_strip_shows_ln_ratio_only_for_mania():
    from nonebot_plugin_osubot.draw.score_svg import _render_map_strip

    data = {
        "mode_code": "MANIA",
        "title": "Map",
        "artist": "Artist",
        "version": "4K",
        "stars": "4.63",
        "bpm": "132",
        "objects": "2,119",
        "length": "4:06",
        "map_id": 5856294,
        "dimensions": [{"name": "KEYS", "current": "4"}],
        "ln_ratio": "37.5%",
    }

    mania_svg = _render_map_strip(data)

    assert "LN占比 37.5%" in mania_svg
    assert "LN占比" not in _render_map_strip({**data, "mode_code": "STD"})


def test_score_atmosphere_has_no_visible_column_seams():
    """Cached background ambience must remain continuous across the canvas."""
    from nonebot_plugin_osubot.draw.card_theme import _ambient
    from nonebot_plugin_osubot.draw.score_svg import HEIGHT, WIDTH

    atmosphere = Image.frombytes("RGBA", (WIDTH, HEIGHT), _ambient(WIDTH, HEIGHT, "#ff5c9d"))
    background = Image.new("RGBA", (WIDTH, HEIGHT), "#587080")
    background.alpha_composite(atmosphere)
    column_colours = list(background.convert("RGB").resize((WIDTH // 4, 1), Image.Resampling.BOX).get_flattened_data())
    jumps = [
        (
            sum(abs(previous - current) for previous, current in zip(column_colours[x - 1], column_colours[x])),
            x * 4,
        )
        for x in range(1, len(column_colours))
    ]

    assert max(jumps)[0] <= 3, max(jumps)


@pytest.mark.asyncio
@pytest.mark.no_cover
async def test_native_score_raster_stays_inside_local_budget():
    """Keep the refined score layout inside the documented hot-path budget."""
    import base64

    from nonebot_plugin_osubot.draw.card_theme import _ambient, stage_jpeg
    from nonebot_plugin_osubot.draw.score_svg import render_score_svg
    from nonebot_plugin_osubot.draw.svg_render import _fitted_background_jpeg, warm_up_native_renderer

    cover = BytesIO()
    avatar = BytesIO()
    Image.new("RGB", (640, 360), "#244466").save(cover, "JPEG")
    Image.new("RGBA", (64, 64), "#44ddaa").save(avatar, "PNG")

    def data_uri(mime: str, raw: bytes) -> str:
        return f"data:image/{mime};base64,{base64.b64encode(raw).decode()}"

    cover_uri = data_uri("jpeg", cover.getvalue())
    avatar_uri = data_uri("png", avatar.getvalue())
    data = {
        "mode_code": "STD",
        "ended_at": "2026.01.25 03:06:43",
        "status": "RANKED",
        "score_version": "lazer",
        "title": "Crystalia",
        "artist": "DJ TOTTO",
        "version": "Meal's Ultra",
        "cover": cover_uri,
        "avatar": avatar_uri,
        "rank_image": avatar_uri,
        "mods": [{"name": "HD"}, {"name": "DT", "speed_change": "1.50x"}],
        "owners": [{"username": f"Mapper {index}", "avatar": avatar_uri} for index in range(20)],
        "dimensions": [
            {"key": "CS", "before": 3.3, "after": 3.3},
            {"key": "AR", "before": 9.8, "after": 10.9},
            {"key": "OD", "before": 9.3, "after": 10.6},
            {"key": "HP", "before": 6, "after": 6},
        ],
        "judgements": [
            {"label": "300", "value": 551, "display": "551"},
            {"label": "100", "value": 22, "display": "22"},
            {"label": "50", "value": 0, "display": "0"},
            {"label": "MISS", "value": 0, "display": "0"},
        ],
        "fc_pp": 1858,
        "ss_pp": 2012,
        "ss_ratio": 1857 / 2012,
        "extra_judgements": ["节点 116/116", "滑条尾 192/193"],
        "components": {"aim": 1234, "accuracy": 103, "speed": 145, "reading": 210},
        "density": [1, 4, 6, 2, 7, 3] * 12,
        "plays": 350000,
        "passes": 60000,
        "original_stars": 7.66,
        "stars": "12.14",
        "bpm": "405",
        "objects": "573",
        "length": "1:18",
        "map_id": 1475722,
        "score": "19,279,990",
        "pp": "1,857",
        "accuracy": "97.44",
        "combo": "881 / 882x",
        "username": "mrekk",
        "user_id": 7562902,
        "country": "AU",
        "global_rank": 1,
        "country_rank": 1,
        "profile_third_value": "Lv.107",
    }

    await warm_up_native_renderer()
    _ambient.cache_clear()
    stage_jpeg.cache_clear()
    _fitted_background_jpeg.cache_clear()
    cold_started = time.perf_counter()
    await render_score_svg(data)
    cold_elapsed = time.perf_counter() - cold_started
    samples = []
    for index in range(3):
        # Exercise the full raster path even with the final JPEG cache enabled.
        data["global_rank"] = index + 2
        started = time.perf_counter()
        await render_score_svg(data)
        samples.append(time.perf_counter() - started)

    # The full first render has a documented local budget of 800 ms.
    assert cold_elapsed < 0.8, cold_elapsed
    # Raster plus final encoding have a combined local budget of 500 ms.
    assert statistics.median(samples) < 0.5, samples


def test_delta_chip_centres_its_content_and_colours_by_direction():
    """A change marker sits optically centred in its pill; red rises, green falls."""
    from nonebot_plugin_osubot.draw.card_theme import FALL, RISE, delta_chip
    from nonebot_plugin_osubot.draw.svg_render import render_svg_jpeg

    for change, colour in (("↑3", RISE), ("(+1,204,331)", RISE), ("↓57", FALL), ("(-0.12%)", FALL)):
        svg, _width = delta_chip(20, 40, change)
        assert f'fill="{colour}"' in svg
        rendered = render_svg_jpeg(
            '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="80">'
            f'<rect width="200" height="80" fill="#ffffff"/>{svg}</svg>',
            width=200,
            height=80,
        )
        with Image.open(rendered) as image:
            pixels = image.convert("RGB").load()
            pill = []
            ink = []
            for y in range(80):
                for x in range(200):
                    red, green, blue = pixels[x, y]
                    if min(red, green, blue) < 240:
                        pill.append((x, y))
                    # The 12% tint has a chroma of 13-20, so anything above 35
                    # is marker ink, including the antialiased edge of thin strokes.
                    if max(red, green, blue) - min(red, green, blue) > 35:
                        ink.append((x, y))
        pill_box = (
            min(x for x, _ in pill),
            min(y for _, y in pill),
            max(x for x, _ in pill),
            max(y for _, y in pill),
        )
        ink_box = (
            min(x for x, _ in ink),
            min(y for _, y in ink),
            max(x for x, _ in ink),
            max(y for _, y in ink),
        )
        left, right = ink_box[0] - pill_box[0], pill_box[2] - ink_box[2]
        top, bottom = ink_box[1] - pill_box[1], pill_box[3] - ink_box[3]
        assert left >= 4, (change, left)
        assert abs(left - right) <= 2, (change, left, right)
        if change in {"↑3", "↓57"}:
            assert abs(top - bottom) <= 2, (change, top, bottom)


@pytest.mark.parametrize("counts", [(1294, 115, 120, 1, 0), (12345, 67890, 54321, 98765, 12345)])
def test_ctb_score_judgement_labels_and_counts_fit(counts):
    from nonebot_plugin_osubot.draw.score_svg import _render_judgements
    from nonebot_plugin_osubot.draw.svg_render import text_width

    labels = ("水果", "大果", "小果粒", "小果粒漏", "MISS")
    rows = [{"label": label, "value": count, "display": f"{count:,}"} for label, count in zip(labels, counts)]
    svg = _render_judgements({"mode_code": "CTB", "judgements": rows})
    nodes = list(ElementTree.fromstring(f"<svg>{svg}</svg>").iter("text"))

    def width(node):
        return text_width(node.text, int(node.attrib["font-size"]), font_kind=node.get("data-font", "torus"))

    for row in rows:
        label = next((node for node in nodes if node.text == row["label"]), None)
        assert label is not None, row["label"]
        value = next(node for node in nodes if node.text == row["display"] and node.get("y") == label.get("y"))

        label_end = float(label.attrib["x"]) + width(label)
        value_start = float(value.attrib["x"]) - width(value)
        assert value_start - label_end >= 8, row["label"]


def test_repeated_card_rasterizes_identical_shapes_once_but_repaints_live_text(monkeypatch):
    from unittest.mock import Mock
    from nonebot_plugin_osubot.draw import svg_render

    rasterize = Mock(wraps=svg_render.svg_to_bytes)
    monkeypatch.setattr(svg_render, "svg_to_bytes", rasterize)

    def render(score, color, width=173):
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="173" height="67">'
            f'<rect width="173" height="67" fill="{color}"/>'
            f'<text x="5" y="45" font-size="30" fill="white">{score}</text></svg>'
        )
        return svg_render.render_svg_jpeg(svg, width=width, height=67).getvalue()

    images = [render(score, "#045570") for score in range(20)]
    assert len(set(images)) == 20
    assert rasterize.call_count == 1
    different = render(19, "#af2342")
    assert different != images[-1]
    render(19, "#af2342", width=174)
    assert rasterize.call_count == 3


@pytest.mark.parametrize(("size", "calls"), [(2_329_132, 1), (3 * 1024**2, 1), (3 * 1024**2 + 1, 2)])
def test_default_bp_list_fits_geometry_cache_but_oversized_layers_do_not(monkeypatch, size, calls):
    from unittest.mock import Mock
    from nonebot_plugin_osubot.draw import svg_render

    # The 30-card BP sample produces a 2,329,132-byte transparent PNG.
    layer = bytes(size)
    rasterize = Mock(return_value=layer)
    monkeypatch.setattr(svg_render, "_geometry_cache", {})
    monkeypatch.setattr(svg_render, "svg_to_bytes", rasterize)
    for _ in range(2):
        assert svg_render._rasterize_geometry("<svg/>", 1500, 3000, "optimizeQuality") is layer
    assert rasterize.call_count == calls
