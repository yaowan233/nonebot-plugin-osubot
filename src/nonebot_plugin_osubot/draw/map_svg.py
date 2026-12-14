"""Native SVG renderers for beatmap and beatmapset information cards."""

# SVG geometry is materially clearer when markup remains on one line.
# ruff: noqa: E501

from __future__ import annotations

from functools import partial
from itertools import groupby, zip_longest
from math import pi

from .svg_components import STAR_STOPS, fitted_text, image, number, rank_seal, text
from .svg_render import CARD_ASSETS, escape_text, file_data_uri, fit_text, render_svg_jpeg_async, text_width


MAP_WIDTH = 1800
MODE_GLYPHS = ("\ue800", "\ue803", "\ue801", "\ue802")

# A full-colour cover and a separate light canvas keep the lettering legible
# independently of the illustration. The set view above retains its own palette.
_MARGIN = 72
_RIGHT = MAP_WIDTH - _MARGIN
_COVER_SIZE = (MAP_WIDTH, 1064)
_SET_COVER_SIZE = (MAP_WIDTH, 712)
_SET_ROW_HEIGHT = 118
_STATS_TOP = _COVER_SIZE[1]
_CHARTS_TOP = _STATS_TOP + 468
_CHARTS_HEIGHT = 424
_TAG_HEIGHT = 112
MAP_HEIGHT = _CHARTS_TOP + _CHARTS_HEIGHT + _TAG_HEIGHT
_ATTR_LEFT = 1002

_INK = "#ffffff"
_BODY = "#f5f3f5"
_MUTED = "#cecad3"
_ROSE = "#ff94cc"
_VIOLET = "#b9acff"
_AQUA = "#93eac7"
_GOLD = "#f6b923"
_EDGE = "#ffffff3d"
_STAGE = "#211e29"
_RULESETS = (("标准模式", "STD"), ("太鼓模式", "TAIKO"), ("接水果模式", "CTB"), ("键盘模式", "MANIA"))
_CARD_FONT = "torus"
_SEMIBOLD = "torus-semibold"
_BOLD = "torus-bold"
_card_width = partial(text_width, font_kind=_CARD_FONT)
_card_fit = partial(fit_text, font_kind=_CARD_FONT)
_card_fitted = partial(fitted_text, font_kind=_CARD_FONT)
_headline = partial(text, font_kind=_SEMIBOLD)


def _line(y: int) -> str:
    return f'<path d="M{_MARGIN} {y}H{_RIGHT}" stroke="{_EDGE}" stroke-width="1.5"/>'


def _header_art(cover: str | None, external_background: bool, size: tuple[int, int] = _COVER_SIZE) -> str:
    width, height = size
    # Leave the artwork unobscured on the right, with the same reading column as /pr.
    if cover:
        art = "" if external_background else image(cover, 0, 0, width, height)
    else:
        art = f'<rect width="{width}" height="{height}" fill="url(#fallback-art)"/>'
    top_stop = '<stop offset=".10" stop-color="#080609" stop-opacity=".50"/>' if size == _SET_COVER_SIZE else ""
    return f"""
<defs>
  <linearGradient id="fallback-art" x2="1" y2=".6">
    <stop stop-color="#502d64"/><stop offset=".56" stop-color="#6f518d"/><stop offset="1" stop-color="#317397"/>
  </linearGradient>
  <linearGradient id="side">
    <stop stop-color="#100f16" stop-opacity=".98"/><stop offset=".12" stop-color="#100f16" stop-opacity=".93"/>
    <stop offset=".32" stop-color="#100d14" stop-opacity=".72"/><stop offset=".58" stop-color="#080609" stop-opacity=".04"/>
    <stop offset="1" stop-color="#080609" stop-opacity="0"/>
  </linearGradient>
  <linearGradient id="band" x2="0" y2="1">
    <stop stop-color="#080609" stop-opacity=".64"/>{top_stop}<stop offset=".21" stop-color="#080609" stop-opacity="0"/>
    <stop offset=".51" stop-color="#080609" stop-opacity="0"/><stop offset=".70" stop-color="#100e15" stop-opacity=".59"/>
    <stop offset="1" stop-color="{_STAGE}"/>
  </linearGradient>
</defs>
{art}
<g data-role="map-artwork-shade">
  <rect width="{width}" height="{height}" fill="url(#side)"/>
  <rect width="{width}" height="{height}" fill="url(#band)"/>
</g>
"""


def _masthead(beatmapset: dict, beatmap: dict | None = None) -> str:
    name, code = ("谱面集", "BEATMAPSET") if beatmap is None else _RULESETS[int(beatmap.get("mode_int") or 0)]
    date = beatmapset.get("ranked_date")
    if beatmap is None and not date and beatmapset.get("last_updated"):
        date = "更新 " + beatmapset["last_updated"]
    plays, favourites = number(beatmapset.get("plays")), number(beatmapset.get("favourites"))
    end = _RIGHT - (_card_width(date, 24) + 58 if date else 0)
    heart = end - _card_width(favourites, 22) - 36
    play = heart - _card_width(plays, 22) - 78
    meta = f"""
<g stroke="#ffffff" stroke-width="2.5" fill="none">
  <circle cx="{play + 12}" cy="72" r="11"/>
  <path d="M{play + 10} 67v10l7-5Z" stroke="none" fill="#fff"/>
</g>
{text(play + 36, 80, plays, 22)}
<path transform="translate({heart} 60)" d="M12 22C9 18 1 13 1 7a6 6 0 0 1 11-3 6 6 0 0 1 11 3C23 13 15 18 12 22Z" fill="{_ROSE}"/>
{text(end, 80, favourites, 22, anchor="end")}
"""
    if date:
        meta += f'<path d="M{end + 30} 60v23" stroke="{_EDGE}" stroke-width="2"/>'
        meta += text(_RIGHT, 80, date, 24, anchor="end")
    return f"""
<g data-role="masthead">
  {text(_MARGIN, 84, "osu!", 44, font_kind=_BOLD, fill=_ROSE)}
  <path d="M{_MARGIN + 103} 56v29" stroke="white" stroke-opacity=".4" stroke-width="2"/>
  {_headline(_MARGIN + 127, 80, f"{name}  ·  {code}", 22)}
  {meta}
</g>"""


_HIGH_STOPS = ((9, "#f6f05c"), (9.9, "#ff8068"), (10.6, "#ff4e6f"), (11.5, "#c645b8"), (12.4, "#6563de"))


def _star_tint(value: float, stops: tuple) -> str:
    """The player card interpolates in linear light, including the colour of stars above 9★."""
    for (low, left), (high, right) in zip(stops, stops[1:]):
        if value <= high:
            t = max(0, (value - low) / (high - low))
            rgb = [
                round(((1 - t) * int(left[i : i + 2], 16) ** 2.2 + t * int(right[i : i + 2], 16) ** 2.2) ** (1 / 2.2))
                for i in (1, 3, 5)
            ]
            return "#{:02x}{:02x}{:02x}".format(*rgb)
    return stops[-1][1]


def _star_badge(stars: float, x: float, cy: float, *, large: bool = False) -> str:
    width, height = (118, 41) if large else (92, 32)
    if stars >= 10:
        width += 14
    base = _star_tint(stars, STAR_STOPS) if stars >= 0.1 else "#aaaaaa"
    ink = "#15131a" if stars < 6.5 else _star_tint(stars, _HIGH_STOPS)
    label = f"{stars:.2f}"
    size = round(height * 0.61)
    symbol = round(height * 0.48)
    icon_width = _card_width("★", symbol)
    left = x + (width - icon_width - 4 - _card_width(label, size, font_kind=_BOLD)) / 2
    return f"""
<rect data-role="star-pill" x="{x}" y="{cy - height / 2}" width="{width}" height="{height}" rx="{height / 2}" fill="{base}"/>
{text(left, cy + height * 0.20, "★", symbol, fill=ink)}
{text(left + icon_width + 4, cy + height * 0.23, label, size, fill=ink, font_kind=_BOLD)}
"""


def _status_badge(status: str, x: float, cy: int) -> str:
    ink = {
        "RANKED": "#88ff82",
        "APPROVED": "#b6f08d",
        "LOVED": "#ff9ac8",
        "QUALIFIED": "#88dcec",
        "PENDING": "#f2cf7a",
    }.get(status, _MUTED)
    width = _card_width(status, 19, font_kind=_BOLD) + 32
    return f"""
<rect x="{x}" y="{cy - 16}" width="{width}" height="32" rx="16" fill="#160b0e" fill-opacity=".88" stroke="{ink}" stroke-opacity=".75" stroke-width="1.8"/>
{text(x + width / 2, cy + 7, status, 19, font_kind=_BOLD, anchor="middle", fill=ink)}
"""


def _mod_labels(mods: list[str], x: float, baseline: int) -> str:
    """Lightweight glyphs and acronyms in the score card's text row."""
    parts = []
    mods = [m for m in mods if m != "NM"]
    if not mods:
        return ""
    size = min(24, max(15, round(610 / (len(mods) * 3.7))))
    parts.append(f'<path d="M{x} {baseline - 22}v26" stroke="{_EDGE}" stroke-width="2"/>')
    x += 24
    for mod in mods:
        name = "V2" if mod == "SV2" else mod
        path = CARD_ASSETS / f"{name}.png"
        if name.isascii() and name.isalnum() and path.is_file():
            parts.append(image(file_data_uri(path), x, baseline - size + 3, size, size, contain=True))
            x += size + 6
        parts.append(text(x, baseline, mod, size, fill=_BODY))
        x += _card_width(mod, size) + 20
    return "".join(parts)


def _header_label(
    x: float,
    baseline: int,
    value: str,
    width: float,
    size: int,
    minimum: int,
    *,
    font: str = _SEMIBOLD,
    fill: str = _INK,
) -> tuple[str, float]:
    """Fit two lines when needed, returning their right edge for adjacent badges."""
    size = _card_fit(value, width, size, minimum, font_kind=font)
    lines = _wrap_text(value, width, size, font_kind=font)
    while len(lines) > 2 and size > max(16, minimum - 6):
        size -= 1
        lines = _wrap_text(value, width, size, font_kind=font)
    if len(lines) > 2:
        lines = [lines[0], lines[1] + "…"]
    right = 0.0
    parts = []
    for index, line in enumerate(lines):
        y = baseline - (len(lines) - index - 1) * (size + 8)
        parts.append(_card_fitted(x, y, line, size, width, fill=fill, font_kind=font))
        right = max(right, _card_width(line, size, font_kind=font))
    return "".join(parts), x + min(width, right)


def _map_hero(payload: dict, *, inline: bool = False) -> str:
    beatmap = payload["map"]
    bpm = number(beatmap.get("bpm"), 1).removesuffix(".0")
    original = number(beatmap.get("original_bpm"), 1).removesuffix(".0")
    bpm_note = f"{60000 / beatmap['bpm']:.0f} ms/拍" if (beatmap.get("bpm") or 0) > 0 else ""
    if beatmap.get("original_bpm") and original != bpm:
        bpm_note = f"原 {original}  ·  {bpm_note}"
    values = [
        ("BPM", bpm, bpm_note),
        ("时长", str(beatmap.get("duration") or "—"), ""),
        ("物件数", number(beatmap.get("objects")), ""),
        ("最大连击", number(beatmap.get("max_combo")) + "x", ""),
    ]
    if beatmap.get("mode_int") == 3:
        ratio = (beatmap.get("sliders") or 0) / max(1, beatmap.get("objects") or 0)
        values.append(("LN占比", f"{ratio:.1%}", ""))
    parts = []
    x = _MARGIN
    step = (_RIGHT - _MARGIN + 64) / len(values)
    for i, (label, value, note) in enumerate(values):
        if inline:
            suffix = {"物件数": "物件", "时长": "", "最大连击": ""}.get(label, label)
            item = " ".join(filter(None, (value, suffix)))
            content = text(x, 381, item, 25, fill=_BODY)
            x += _card_width(item, 25) + 24
            if note:
                content += text(x - 12, 380, note, 19, fill=_MUTED)
                x += _card_width(note, 19) + 12
            if i + 1 < len(values):
                content += f'<circle cx="{x}" cy="372" r="2.8" fill="{_BODY}"/>'
                x += 24
        else:
            x = _MARGIN + i * step
            content = text(x, 892, label, 25, fill=_BODY)
            content += _headline(x, 974, value, _card_fit(value, step - 96, 58, 34, font_kind=_SEMIBOLD))
            if note:
                content += _card_fitted(x + 80, 892, note, _card_fit(note, step - 160, 20, 16), step - 160, fill=_MUTED)
            if i:
                content += f'<path d="M{x - 60} 860v134" stroke="{_EDGE}" stroke-width="2"/>'
        parts.append(f'<g data-role="map-quick-metric">{content}</g>')
    return "".join(parts)


def _mapper_credits(beatmapset: dict, beatmap: dict | None = None, *, cy: int) -> str:
    creator = beatmapset.get("creator") or "—"
    authors = (beatmap or {}).get("owners") or []
    avatar = beatmapset.get("avatar")
    portrait = (
        image(avatar, _MARGIN, cy - 32, 64, 64, clip="mapper-portrait")
        if avatar
        else _headline(_MARGIN + 32, cy + 10, creator[0], 28, anchor="middle")
    )
    x = _MARGIN + 84
    name, _ = _header_label(x, cy + 3, creator, 312, 31, 21)
    label = "谱面集作者" if beatmap is None else "谱面组作者" if authors else "谱师"
    credits = name + text(x, cy + 36, label, 20, fill=_MUTED)
    detail = " / ".join(authors) if beatmap is not None else beatmapset.get("source")
    if detail:
        x += min(312, max(150, _card_width(creator, 31, font_kind=_SEMIBOLD))) + 62
        names, _ = _header_label(x, cy + 3, detail, 948 - x, 28, 19)
        credits += names + text(x, cy + 36, "难度作者" if authors else "来源", 20, fill=_MUTED)
    return f"""
<defs><clipPath id="mapper-portrait"><circle cx="{_MARGIN + 32}" cy="{cy}" r="32"/></clipPath></defs>
<circle cx="{_MARGIN + 32}" cy="{cy}" r="32" fill="#3e3846"/>{portrait}
{credits}
"""


def _song_details(payload: dict, *, picker: bool) -> str:
    beatmapset, beatmap = payload["set"], payload["map"]
    title = beatmapset.get("title_unicode") or beatmapset.get("title") or "—"
    artist = beatmapset.get("artist_unicode") or beatmapset.get("artist") or "—"
    version = beatmap.get("version") or "—"
    status = str(beatmapset.get("status") or "unknown").upper()
    title_text, _ = _header_label(_MARGIN, 242, title, 1120, 74, 38, font=_BOLD)
    version_text, end = _header_label(_MARGIN, 320, version, 692, 33, 22)
    ids = f"BID {beatmap.get('id') or '—'}    /    SID {beatmapset.get('id') or '—'}"
    if beatmap.get("converted"):
        ids = "转谱   " + ids
    stars = float(beatmap.get("stars") or 0)
    return f"""
{_card_fitted(_MARGIN, 150, artist, _card_fit(artist, 970, 32, 20), 970, fill=_BODY, role="map-artist")}
<g data-role="map-title">{title_text}</g>
<g data-role="current-difficulty">
  {version_text}
  {_star_badge(stars, end + 24, 308, large=True)}
  {_status_badge(status, end + (178 if stars >= 10 else 164), 308)}
</g>
{_map_hero(payload, inline=picker)}
{_mapper_credits(beatmapset, beatmap, cy=468 if picker else 429)}
{text(_RIGHT, 742 if picker else 712, ids, 23, fill=_BODY, anchor="end")}
{_line(795)}
"""


def difficulty_window(difficulties: list[dict]) -> tuple[int, list[dict]]:
    """Keep the calculated difficulties and the five visible tabs in sync."""
    active = next((i for i, item in enumerate(difficulties) if item.get("current")), 0)
    start = max(0, min(active - 2, len(difficulties) - 5))
    return active, difficulties[start : start + 5]


def _difficulty_list_svg(difficulties: list[dict], beatmap: dict) -> str:
    active, visible = difficulty_window(difficulties)
    tabs = [
        text(_MARGIN, 858, "同组难度", 24, fill=_BODY),
        text(_RIGHT, 858, f"{active + 1} / {len(difficulties)}", 23, fill=_MUTED, anchor="end"),
    ]
    step = (_RIGHT - _MARGIN + 42) / len(visible)
    width = step - 46
    for i, item in enumerate(visible):
        selected = item is difficulties[active]
        x = _MARGIN + i * step
        mode = int(item.get("mode") or 0)
        sr = float(item.get("stars") or 0)
        if selected:
            mode = int(beatmap.get("mode_int", mode))
            sr = float(beatmap.get("stars", sr))
        ink = _ROSE if selected else _BODY
        name = item.get("version") or "—"
        name_svg, _ = _header_label(x + 42, 915, name, width - 42, 28 if selected else 24, 18, fill=ink)
        # Leave the same space for one- and two-digit star badges.
        bid_x = x + 126
        rating = _star_badge(sr, x, 960)
        if item.get("fallback"):
            rating += text(bid_x, 967, "原谱", 18, fill=_MUTED)
            bid_x += 50
        if item.get("id"):
            bid = f"BID {item['id']}"
            size = _card_fit(bid, x + width - bid_x, 20, 14)
            rating += text(bid_x, 967, bid, size, fill=_MUTED, role="difficulty-bid")

        authors = " / ".join(item.get("owners") or [])
        credit = ""
        if authors:
            space = width - 30
            size = _card_fit(authors, space, 21, 16)
            credit = f"""
<g transform="translate({x} 1000) scale(.83)" stroke="{_MUTED}" fill="none" stroke-linecap="round" stroke-linejoin="round" stroke-width="2">
  <path d="M3 21l4.9-1.2L20.6 7.1a2.5 2.5 0 0 0 0-3.5l-.2-.2a2.5 2.5 0 0 0-3.5 0L4.2 16.1 3 21ZM14.5 5.8l3.7 3.7M4.2 16.1l3.7 3.7"/>
</g>
{_card_fitted(x + 30, 1017, authors, size, space, fill=_MUTED, role="difficulty-owners")}"""
        if i:
            tabs.append(f'<path d="M{x - 24} 890v134" stroke="{_EDGE}" stroke-width="1.5"/>')
        if selected:
            tabs.append(f'<rect x="{x}" y="1046" width="{width}" height="4" rx="2" fill="{_ROSE}"/>')
        tabs.append(f"""
<g data-role="difficulty-tab" data-selected="{str(selected).lower()}">
  {_mode_glyph(mode, x + 15, 917, ink, size=32)}
  {name_svg}
  {rating}
  {credit}
</g>""")
    return "".join(tabs)


def _map_params(payload: dict) -> str:
    beatmap = payload["map"]
    stars = float(beatmap.get("stars") or 0)
    original = float(beatmap.get("original_stars", stars))
    delta = stars - original
    changed = abs(delta) >= 0.005
    heading = "谱面属性 · 模组前后对比" if changed else "谱面属性"
    heading_y = _STATS_TOP + 78
    parts = [f'<g data-role="map-stats-panel">{text(_ATTR_LEFT, heading_y, heading, 26, fill=_INK)}']
    if changed:
        description = f"难度星级评定 {original:.2f} → {stars:.2f}"
        if beatmap.get("mods"):
            description += " · 模组加成: " + ", ".join(beatmap["mods"])
        parts.append(
            f'<g data-role="star-change-card"><title>{escape_text(description)}</title>'
            + text(_RIGHT - 136, heading_y, "原 " + number(original, 2), 21, fill=_MUTED, anchor="end")
            + text(_RIGHT, heading_y, f"★ {delta:+.2f}", 23, fill=_ROSE if delta > 0 else _AQUA, anchor="end")
            + "</g>"
        )
    parts.append(_attributes(beatmap.get("stats") or []))
    return "".join(parts) + "</g>"


def _attributes(stats: list[dict]) -> str:
    """Match the vertical meter order of the ruleset in song select."""
    if not stats:
        return ""
    maximum = max([10.0] + [float(s[key]) for s in stats for key in ("before", "after")])
    step = min(134, 360 / len(stats))
    has_details = any(stat.get("detail") for stat in stats)
    start = _ATTR_LEFT + (312 if has_details else 204)
    show_originals = any(s["before"] != s["after"] for s in stats)
    width = _RIGHT - start - (192 if show_originals else 110)
    parts = [
        f"""
<defs>
  <linearGradient id="attr-gradient" gradientUnits="userSpaceOnUse" x2="{width}">
    <stop stop-color="#aea3d8"/><stop offset="1" stop-color="{_VIOLET}"/>
  </linearGradient>
</defs>"""
    ]
    for index, stat in enumerate(stats):
        key = stat["key"]
        cy = _STATS_TOP + 274 + (index - (len(stats) - 1) / 2) * step
        label = text(_ATTR_LEFT, cy + 10, key, 26, fill=_BODY, weight=700)
        label += _headline(_ATTR_LEFT + 92, cy + 8, stat.get("name", ""), 19, fill=_MUTED)
        if stat.get("detail"):
            label += text(start - 28, cy + 8, stat["detail"], 19, fill=_MUTED, anchor="end")
        before, after = float(stat["before"]), float(stat["after"])
        digits = 0 if key == "KEYS" else 1
        changed = number(before, digits) != number(after, digits)
        accent = _ROSE if after > before else _AQUA
        old_x = max(0, before) / maximum * width
        new_x = max(0, after) / maximum * width
        overlay = ""
        if changed:
            label += text(_RIGHT - 94, cy + 8, number(before, digits) + " →", 20, fill=_MUTED, anchor="end")
            overlay = (
                f'<path d="M{old_x} 0H{new_x}" stroke="{accent}"/>'
                f'<circle cx="{old_x}" cy="0" r="6" fill="{_STAGE}" stroke="{_BODY}" stroke-width="2"/>'
            )
        parts.append(f"""
<g data-role="attribute">
  {label}
  {_headline(_RIGHT, cy + 12, number(after, digits), 33, anchor="end", fill=accent if changed else _INK)}
  <g transform="translate({start} {cy})" stroke-width="10" stroke-linecap="round">
    <path d="M0 0H{width}" stroke="#ffffff24"/>
    <path d="M0 0H{new_x}" stroke="url(#attr-gradient)"/>
    {overlay}
  </g>
</g>""")
    return "".join(parts)


def _pp_component_items(mode: int, components: dict) -> list[tuple[str, float]]:
    if mode == 0:
        items = [
            ("瞄准", components.get("aim", 0)),
            ("速度", components.get("speed", 0)),
            ("判定", components.get("accuracy", 0)),
        ]
        for key, label in (("reading", "读图"), ("flashlight", "手电")):
            if components.get(key, 0) > 0:
                items.append((label, components[key]))
        return items
    if mode == 1:
        return [("难度", components.get("difficulty", 0)), ("判定", components.get("accuracy", 0))]
    if mode == 2:
        return [("接果", components.get("catch", 0))]
    return [("难度", components.get("difficulty", 0))]


def _pp_chart(points: list[dict], left: float, right: float) -> str:
    if not points:
        return ""
    points = sorted(points, key=lambda p: p["accuracy"])
    values = [float(point["pp"]) for point in points]
    low, high = min(values), max(values)
    step = (right - left) / max(1, len(points) - 1)
    baseline, span, value_size, label_size = _STATS_TOP + 350, 125, 25, 21
    label_y = baseline + 55
    markers, line = [], []
    for index, (point, value) in enumerate(zip(points, values)):
        x = left + index * step if len(points) > 1 else (left + right) / 2
        ratio = (value - low) / (high - low) if high > low else 0.5
        y = baseline - 12 - span * ratio
        selected = bool(point.get("selected"))
        color = _ROSE if selected else _VIOLET
        label = f"{point['accuracy']:g}%"
        value_label = number(value, 1)
        line.append(f"{x:.1f},{y:.1f}")
        label_svg = text(
            x,
            y - 27,
            value_label,
            _card_fit(value_label, step - 12, value_size, 14, font_kind=_SEMIBOLD),
            fill=_ROSE if selected else _INK,
            anchor="middle",
            font_kind=_SEMIBOLD,
        )
        label_svg += text(
            x,
            label_y,
            label,
            _card_fit(label, step - 10, label_size, 14),
            fill=_ROSE if selected else _MUTED,
            anchor="middle",
        )
        markers.append(f"""
<g data-role="scenario-point" data-selected="{str(selected).lower()}">
  <path d="M{x} {y}V{baseline}" stroke="#ffffff50" stroke-dasharray="3 4"/>
  <circle cx="{x}" cy="{y}" r="{11 if selected else 6}" fill="{color}" fill-opacity=".14"/>
  <circle cx="{x}" cy="{y}" r="{6 if selected else 4.5}" fill="{_STAGE}" stroke="{color}" stroke-width="3"/>
  {label_svg}
</g>""")
    return f"""
<defs>
  <linearGradient id="pp-area" x2="0" y2="1">
    <stop stop-color="#bfa7ec" stop-opacity=".36"/><stop offset="1" stop-color="#c4a4e1" stop-opacity=".03"/>
  </linearGradient>
  <linearGradient id="pp-trace" gradientUnits="userSpaceOnUse" x1="{left}" x2="{right}">
    <stop stop-color="{_VIOLET}"/><stop offset="1" stop-color="#ff94cc"/>
  </linearGradient>
</defs>
<path d="M{left} {baseline}H{right}" stroke="{_EDGE}"/>
<polygon points="{left},{baseline} {" ".join(line)} {right},{baseline}" fill="url(#pp-area)"/>
<polyline points="{" ".join(line)}" fill="none" stroke="url(#pp-trace)" stroke-width="3.5" stroke-linejoin="round"/>
{"".join(markers)}
"""


def _performance_panel(payload: dict, *, picker: bool) -> str:
    beatmap, scenario = payload["map"], payload.get("scenario")
    points = scenario["points"] if scenario else beatmap.get("pp_matrix")
    pp = number(scenario["pp"] if scenario else beatmap.get("ss_pp"), 1)
    size = _card_fit(pp, 540, 98, 58, font_kind=_BOLD)
    y = 578 if picker else 548
    right = 884
    title = "目标 PP" if scenario else "SS 表现值"
    rules = "stable" if "CL" in (beatmap.get("mods") or []) else "lazer"
    hint = scenario["label"] if scenario else f"全连击 PP 预估  ·  {rules}"
    if beatmap.get("lazer_only"):
        hint += " only" if hint.endswith("lazer") else "  ·  lazer only"
    hint_size = _card_fit(hint, 600, 25, 17)
    summary_x = _MARGIN + min(600, _card_width(hint, hint_size)) + 42
    badge = "" if scenario else rank_seal("X", _MARGIN + 131, y - 24, width=57, height=28)
    mod_x = _MARGIN + (119 if scenario else 215)
    summary = ""
    if scenario:
        summary = f"SS  {number(beatmap.get('ss_pp'), 1)} pp   ·   目标 ★ {number(scenario.get('stars'), 2)}"
    values = (scenario or beatmap).get("pp_components")
    components = _pp_component_items(beatmap.get("mode_int", 0), values) if values else []
    parts = [text(_MARGIN, _STATS_TOP + 78, "表现分预估", 26)]
    step = min(164, 626 / max(1, len(components)))
    colors = (_VIOLET, _ROSE, _AQUA, "#78cbff", _GOLD)
    total = sum(value for _, value in components)
    show_distribution = total > 0 and len(components) > 1
    bar_x = _MARGIN
    for i, (label, value) in enumerate(components):
        x = right - (len(components) - i - 1) * step
        value_label = f"{label}  {number(value)}"
        label_size = _card_fit(value_label, step - 30, 22, 16, font_kind=_SEMIBOLD)
        if show_distribution:
            dot_x = x - _card_width(value_label, label_size, font_kind=_SEMIBOLD) - 12
            parts.append(f'<circle cx="{dot_x}" cy="{_STATS_TOP + 70}" r="4.5" fill="{colors[i]}"/>')
            width = (right - _MARGIN) * value / total
            if width > 0:
                parts.append(
                    f'<rect data-role="pp-share" x="{bar_x}" y="{_STATS_TOP + 109}" width="{max(1, width - 3)}" height="6" rx="3" fill="{colors[i]}"/>'
                )
            bar_x += width
        parts.append(_headline(x, _STATS_TOP + 78, value_label, label_size, fill=_BODY, anchor="end"))
    detail = "".join(parts)
    return f"""
<g data-role="performance-scenario">
  {text(_MARGIN, y, title, 23, fill=_BODY)}{badge}
  {_mod_labels(beatmap.get("mods") or [], mod_x, y)}
  {text(_MARGIN, y + 106, pp, size, font_kind=_BOLD)}
  {text(_MARGIN + 14 + _card_width(pp, size, font_kind=_BOLD), y + 104, "pp", 37)}
  {_card_fitted(_MARGIN, y + 164, hint, hint_size, 600, fill=_BODY)}
  {text(summary_x, y + 164, summary, 22, fill=_MUTED) if summary else ""}
  {detail}
  {_pp_chart(points or [], _MARGIN + 44, right - 44)}
</g>"""


def _gameplay_panel(payload: dict, *, picker: bool) -> str:
    return f"""
{_line(_STATS_TOP)}
<path d="M936 {_STATS_TOP + 48}V{_CHARTS_TOP - 48}" stroke="{_EDGE}" stroke-width="1.5"/>
{_performance_panel(payload, picker=picker)}
{_map_params(payload)}
"""


def _object_panel(beatmap: dict) -> str:
    counts = [int(beatmap.get(key) or 0) for key in ("circles", "sliders", "spinners")]
    total = sum(counts)
    labels = beatmap.get("object_labels") or ("圆圈", "滑条", "转盘")
    palette = ("#70cfff", "#a4d945", "#ffd85a")
    if beatmap.get("mode_int") == 3 and not counts[2]:
        counts.pop()
    segments, legend = [], []
    offset = 0.0
    center_y = _CHARTS_TOP + 249
    radius = 70
    circumference = 2 * pi * radius
    for index, (value, label, color) in enumerate(zip(counts, labels, palette)):
        ratio = value / max(1, total)
        length = ratio * circumference
        if length > 0:
            segments.append(
                f'<circle r="{radius}" stroke="{color}" stroke-dasharray="{length:.3f} {circumference:.3f}" stroke-dashoffset="{-offset:.3f}"/>'
            )
        offset += length
        cy = center_y - 108 + (index + 0.5) * 216 / len(counts)
        percent = "<0.1%" if 0 < ratio < 0.001 else f"{ratio:.1%}"
        legend.append(
            f'<rect x="278" y="{cy - 13}" width="7" height="23" rx="2" fill="{color}"/>'
            + _headline(302, cy + 8, label, 22, fill=_BODY)
            + _headline(464, cy + 9, number(value), 27, fill=_INK, anchor="end")
            + text(584, cy + 8, percent, 19, fill=_MUTED, anchor="end")
        )
    drain = beatmap.get("drain_duration")
    amount = number(total)
    return f"""
<g data-role="object-composition">
  {text(_MARGIN, _CHARTS_TOP + 76, "物件构成", 26)}
  {text(584, _CHARTS_TOP + 76, f"游玩时长   {drain}", 21, anchor="end", fill=_MUTED) if drain else ""}
  <g transform="translate(152 {center_y}) rotate(-90)" stroke-width="18" fill="none">
    <circle r="{radius}" stroke="{_EDGE}"/>{"".join(segments)}
  </g>
  {_headline(152, center_y + 1, amount, _card_fit(amount, 106, 34, 18, font_kind=_SEMIBOLD), fill=_INK, anchor="middle", weight=700)}
  {text(152, center_y + 36, "物件", 19, fill=_MUTED, anchor="middle")}
  {"".join(legend)}
</g>"""


def _rating_summary(beatmap: dict, *, x: int = 1238, top: int = _CHARTS_TOP) -> str:
    votes = int(beatmap.get("rating_votes") or 0)
    rating = beatmap.get("rating")
    ratings = (beatmap.get("rating_distribution") or [])[-10:]
    rating_max = max(ratings, default=0)
    bars = []
    for index, count in enumerate(ratings):
        if count > 0:
            height = max(2, 38 * count / rating_max)
            bars.append(f'<rect x="{index * 11}" y="{38 - height}" width="6" height="{height}" rx="2" fill="{_GOLD}"/>')
    score = number(rating, 2) if rating is not None and votes else "暂无评分"
    return f"""
{text(x, top + 76, "玩家评价", 26)}
{text(x + 490, top + 76, number(votes) + " 票", 20, anchor="end", fill=_MUTED) if votes else ""}
{_headline(x, top + 171, score, 54 if votes else 24, fill=_INK if votes else _MUTED)}
<g data-role="rating-bars" transform="translate({x + 259} {top + 110}) scale(2.2 1.7)">{"".join(bars)}</g>
"""


def _failure_chart(beatmap: dict) -> str:
    baseline = _CHARTS_TOP + 316
    failures = beatmap.get("fail_points") or []
    exits = beatmap.get("exit_points") or []
    bins = list(zip_longest(failures, exits, fillvalue=0))
    peak = max(map(sum, bins), default=0)
    if not peak:
        return text(910, baseline - 48, "暂无数据", 22, fill=_MUTED, anchor="middle")

    step = 440 / len(bins)
    histogram = []
    for index, counts in enumerate(bins):
        y = baseline - 1
        for count, color in zip(counts, (_ROSE, _VIOLET)):
            if count:
                height = max(2, 106 * count / peak)
                y -= height
                histogram.append(
                    f'<rect x="{690 + step * index:.2f}" y="{y:.2f}" width="{step * 0.8:.2f}" height="{height:.2f}" rx="1" fill="{color}"/>'
                )

    # Keep the original failure peak, independent of early exits.
    values, label = (failures, "失败") if any(failures) else (exits, "退出")
    position = (values.index(max(values)) + 0.5) / len(values)
    legends = []
    for x, name, points, color in ((690, "失败", failures, _ROSE), (917, "退出", exits, _VIOLET)):
        if points:
            legends.append(f'<circle cx="{x + 6}" cy="{_CHARTS_TOP + 172}" r="5" fill="{color}"/>')
            legends.append(text(x + 22, _CHARTS_TOP + 179, f"{name}  {number(sum(points))}", 20, fill=color))
    return f"""
<g data-role="failure-bars">{"".join(histogram)}</g>
{"".join(legends)}
<path d="M690 {baseline}H1130" stroke="{_EDGE}"/>
{text(690, baseline + 44, "0%", 19, fill=_MUTED)}{text(910, baseline + 44, f"{label}峰值  {position:.0%}", 19, fill=_MUTED, anchor="middle")}
{text(1130, baseline + 44, "100%", 19, fill=_MUTED, anchor="end")}
"""


def _map_rating_and_failures(payload: dict) -> str:
    beatmap = payload["map"]
    plays, passes = beatmap.get("plays") or 0, beatmap.get("passes") or 0
    heading = "失败与退出分布" if beatmap.get("exit_points") else "失败位置分布"
    label = "原谱通过" if beatmap.get("converted") else "通过"
    summary = f"{label}  {number(passes)} / {number(plays)}" if plays else "暂无游玩记录"
    rate = f"{passes / plays:.1%}" if plays else "—"
    return f"""
<g data-role="community">
  {_rating_summary(beatmap)}
  {_headline(690, _CHARTS_TOP + 76, heading, 26)}
  {text(1130, _CHARTS_TOP + 76, "通过率   " + rate, 21, fill=_AQUA, anchor="end")}
  {_card_fitted(690, _CHARTS_TOP + 130, summary, 22, 440, fill=_MUTED)}
  {_failure_chart(beatmap)}
</g>"""


def _metadata(beatmapset: dict) -> tuple[str, int]:
    rows = []
    fields = (
        ("流派", beatmapset.get("genre"), 1238, 240, 155),
        ("语言", beatmapset.get("language"), 1500, 240, 152),
        ("来源", beatmapset.get("source"), 1238, 300, 414),
        ("提名", beatmapset.get("nominations"), 1238, 360, 414),
    )
    extra = 0
    for label, value, x, offset, width in fields:
        y = _CHARTS_TOP + offset + extra
        rows.append(_headline(x, y, label, 19, fill=_MUTED))
        size = _card_fit(value or "—", width, 23, 18)
        lines = _wrap_text(value or "—", width, size, font_kind=_CARD_FONT)
        rows.extend(text(x + 76, y + i * 36, line, size, fill=_BODY) for i, line in enumerate(lines))
        extra += max(0, len(lines) - 1) * 36
    footer, height = _tag_footer(beatmapset, MAP_HEIGHT - _TAG_HEIGHT + extra)
    return "".join(rows) + footer, height


def _tag_footer(beatmapset: dict, footer_y: int) -> tuple[str, int]:
    tags = beatmapset.get("tags") or []
    if isinstance(tags, list):
        tags = " ".join(tags)
    tag_x = _MARGIN + 166
    max_width = _RIGHT - tag_x
    lines = _wrap_text(tags, max_width, 19, separator="     ", font_kind=_CARD_FONT) or ["暂无标签"]
    # Balance a short final line without increasing the height of the footer.
    if len(lines) > 1 and _card_width(lines[-1], 19) < max_width / 2:
        target = sum(_card_width(line, 19) for line in lines) / len(lines)
        balanced = _wrap_text(tags, min(max_width, target + 84), 19, separator="     ", font_kind=_CARD_FONT)
        if len(balanced) == len(lines):
            lines = balanced
    rows = [_line(footer_y)]
    alternate = "  ·  ".join(
        beatmapset[key]
        for key in ("artist", "title")
        if beatmapset.get(key) and beatmapset.get(f"{key}_unicode") and beatmapset[key] != beatmapset[f"{key}_unicode"]
    )
    community = " · ".join(beatmapset.get("community_tags") or [])
    sections = [
        ("罗马字", _wrap_text(alternate, max_width, 21, font_kind=_CARD_FONT), 21, _BODY),
        ("玩家标签", _wrap_text(community, max_width, 21, separator="   ", font_kind=_CARD_FONT), 21, _VIOLET),
        ("标签", lines, 19, _MUTED),
    ]
    line_y = footer_y
    for label, values, size, color in sections:
        if not values:
            continue
        line_y += 64 if line_y == footer_y else 60
        rows.append(text(_MARGIN, line_y, label, 22, fill=_MUTED))
        for i, line in enumerate(values):
            if i:
                line_y += 50
            rows.append(text(tag_x, line_y, line, size, fill=color))
    return "".join(rows), line_y + (_TAG_HEIGHT - 64)


def _map_details(payload: dict) -> tuple[str, int]:
    metadata, height = _metadata(payload["set"])
    body = f"""
{_line(_CHARTS_TOP)}
<path d="M636 {_CHARTS_TOP + 56}v{_CHARTS_HEIGHT - 112} M1184 {_CHARTS_TOP + 56}v{_CHARTS_HEIGHT - 112}"
      stroke="{_EDGE}" stroke-width="1.5" fill="none"/>
{_object_panel(payload["map"])}
{_map_rating_and_failures(payload)}
<g data-role="map-tags">{metadata}</g>"""
    return body, height


def build_map_svg(payload: dict, *, external_background: bool = False) -> tuple[str, int]:
    beatmapset, beatmap = payload["set"], payload["map"]
    difficulties = payload.get("difficulties") or []
    picker = len(difficulties) > 1
    body, height = _map_details(payload)
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" data-font="torus" data-artwork-align="right" width="{MAP_WIDTH}" height="{height}" viewBox="0 0 {MAP_WIDTH} {height}">
<rect y="{_STATS_TOP}" width="{MAP_WIDTH}" height="{height - _STATS_TOP}" fill="{_STAGE}"/>
{_header_art(beatmapset.get("cover"), external_background)}
{_masthead(beatmapset, beatmap)}
{_song_details(payload, picker=picker)}
{_difficulty_list_svg(difficulties, beatmap) if picker else ""}
{_gameplay_panel(payload, picker=picker)}
{body}
</svg>"""
    return svg, height


def _wrap_text(
    value: object, max_width: float, size: int, *, separator: str = " ", font_kind: str | None = None
) -> list[str]:
    """Wrap every character of a label without silently dropping trailing tags."""
    words = str(value or "").split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current}{separator}{word}" if current else word
        if text_width(candidate, size, font_kind=font_kind) <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
            current = ""
        while text_width(word, size, font_kind=font_kind) > max_width:
            split_at, high = 1, len(word)
            while split_at < high:
                middle = (split_at + high + 1) // 2
                if text_width(word[:middle], size, font_kind=font_kind) <= max_width:
                    split_at = middle
                else:
                    high = middle - 1
            lines.append(word[:split_at])
            word = word[split_at:]
        current = word
    if current:
        lines.append(current)
    return lines


def _mode_glyph(mode: int, x: float, y: float, color: str, *, size: int = 25) -> str:
    return (
        f'<text x="{x}" y="{y}" font-family="Extra" font-size="{size}" font-weight="400" '
        f'text-anchor="middle" fill="{color}" data-font="extra">{escape_text(MODE_GLYPHS[mode])}</text>'
    )


def _set_identity(info: dict) -> str:
    title = info.get("title_unicode") or info["title"]
    artist = info.get("artist_unicode") or info["artist"]
    title_text, _ = _header_label(_MARGIN, 242, title, 846, 74, 38, font=_BOLD)
    status = (info.get("status") or "unknown").upper()
    x = _MARGIN + _card_width(status, 19, font_kind=_BOLD) + 60
    bpm = number(info["bpm"], 1).removesuffix(".0")
    timing = f"{bpm} BPM    ·    {info['duration']}"
    details = "    ·    ".join(filter(None, (info.get("genre"), info.get("language"))))
    separator_x = x + _card_width(timing, 27) + 34
    category = ""
    if details:
        category = f'<path d="M{separator_x} 296v24" stroke="{_EDGE}" stroke-width="2"/>'
        category += _card_fitted(separator_x + 34, 316, details, 23, 944 - separator_x, fill=_BODY)
    return f"""
{_card_fitted(_MARGIN, 150, artist, _card_fit(artist, 846, 32, 20), 846, fill=_BODY)}
<g data-role="set-title">{title_text}</g>
{_status_badge(status, _MARGIN, 308)}
{text(x, 317, timing, 27, fill=_BODY)}
{category}
{_mapper_credits(info, cy=406)}
{text(_RIGHT, 449, f"SID {info['id']}", 23, anchor="end", fill=_BODY)}
{_line(504)}
"""


def _set_spectrum(ratings: list[float]) -> str:
    left, right, cy = 980, _RIGHT - 8, 625
    low, high = min(ratings), max(ratings)

    def ratio(sr):
        return (sr - low) / (high - low) if high > low else 0.5

    stops = [low, *(v for v, _ in STAR_STOPS if low < v < high), high]
    gradient = "".join(f'<stop offset="{ratio(v):.4f}" stop-color="{_star_tint(v, STAR_STOPS)}"/>' for v in stops)
    # Keep the exact star position. Move close markers above/below the scale instead of shifting them sideways.
    dots, stems = [], []
    last_x = dict.fromkeys((0, -1, 1, -2, 2), 0.0)
    for sr in sorted(ratings):
        x = left + (right - left) * ratio(sr)
        lane = next((i for i in last_x if x - last_x[i] >= 18), 0)
        last_x[lane] = x
        y = cy + lane * 18
        if lane:
            stems.append(f'<path d="M{x:.2f} {cy}V{y}" stroke="#fff" stroke-width="2" opacity=".5"/>')
        dots.append(
            f'<circle data-role="spectrum-node" cx="{x:.2f}" cy="{y}" r="7" fill="{_star_tint(sr, STAR_STOPS)}" stroke="#ffffff" stroke-width="2.4"/>'
        )
    span = f"{low:.2f} – {high:.2f}" if high != low else f"{high:.2f}"
    return f"""
<defs><linearGradient id="bmap-spectrum-gradient">{gradient}</linearGradient></defs>
{_headline(left - 8, 568, "星级分布", 23, fill=_BODY)}
{_headline(_RIGHT, 568, span, 29, anchor="end")}
<rect x="{left}" y="{cy - 3}" width="{right - left}" height="6" rx="3" fill="url(#bmap-spectrum-gradient)" stroke="#ffffff" stroke-opacity=".22" stroke-width="1.5"/>
{"".join(stems)}{"".join(dots)}
"""


def _set_overview(payload: dict) -> str:
    ratings = [item["stars"] for item in payload["difficulties"]]
    values = (
        (_MARGIN, 132, "难度数量", str(len(ratings))),
        (308, 145, "平均星级", number(sum(ratings) / len(ratings), 2)),
        (556, 310, "累计通过", number(payload["set"]["passes"])),
    )
    parts = []
    for x, width, label, value in values:
        if x != _MARGIN:
            parts.append(f'<path d="M{x - 52} 555v93" stroke="{_EDGE}" stroke-width="2"/>')
        size = _card_fit(value, width, 55, 32, font_kind=_SEMIBOLD)
        parts.append(_headline(x, 568, label, 23, fill=_BODY) + _headline(x, 648, value, size))
    parts.append(f'<path d="M920 555v93" stroke="{_EDGE}" stroke-width="2"/>')
    return "".join(parts) + _set_spectrum(ratings)


def _owner_portraits(owners: list[dict], index: int, y: int) -> str:
    x = 574
    parts = []
    for i, owner in enumerate(owners[:3]):
        cx = x + 23 + i * 34
        clip = f"owner-{index}-{i}"
        parts.append(f'<defs><clipPath id="{clip}"><circle cx="{cx}" cy="{y}" r="23"/></clipPath></defs>')
        parts.append(f'<circle cx="{cx}" cy="{y}" r="24" fill="#484251" stroke="{_STAGE}" stroke-width="3"/>')
        if owner.get("avatar"):
            parts.append(image(owner["avatar"], cx - 23, y - 23, 46, 46, clip=clip))
        else:
            parts.append(_headline(cx, y + 8, (owner.get("username") or "?")[0], 21, anchor="middle"))
    return "".join(parts)


# Keep the positions of timing, combo and pass rate stable between rulesets.
_SET_PARAMETERS = (
    ("CS", "HP", "OD", "AR"),
    ("音符", "滚奏", "HP", "OD"),
    ("CS", "HP", "OD", "AR"),
    ("键数", "HP", "OD", "LN 占比"),
)


def _set_parameters(item: dict) -> tuple[str, ...]:
    def stat(key: str) -> str:
        return number(item[key], 1).removesuffix(".0")

    hp, od = stat("hp"), stat("od")
    circles, sliders = item.get("circles"), item.get("sliders")
    if item["mode"] == 1:
        return number(circles) if circles is not None else "—", number(sliders) if sliders is not None else "—", hp, od
    if item["mode"] == 3:
        objects = (circles or 0) + (sliders or 0)
        ratio = f"{sliders / objects:.1%}" if objects and sliders is not None else "—"
        return stat("cs") + "K", hp, od, ratio
    return stat("cs"), hp, od, stat("ar")


def _set_row(item: dict, index: int, top: int, show_owners: bool, columns: tuple[int, ...]) -> tuple[str, int]:
    mode = int(item["mode"])
    x = 170
    width = (540 if show_owners else columns[0] - 80) - x
    name = item.get("version") or "—"
    size = _card_fit(name, width, 28, 21, font_kind=_SEMIBOLD)
    lines = _wrap_text(name, width, size, font_kind=_SEMIBOLD)
    owners = (item.get("owners") or []) if show_owners else []
    owner_x = 636 + 34 * (min(3, len(owners)) - 1)
    names = " / ".join(o["username"] for o in owners)
    owner_size = _card_fit(names, 888 - owner_x, 24, 19)
    author_lines = _wrap_text(names, 888 - owner_x, owner_size, font_kind=_CARD_FONT)
    height = max(_SET_ROW_HEIGHT + 30 * (len(lines) - 1), 40 + 30 * len(author_lines))
    cy = top + height // 2
    badge_y = cy + 24 + 15 * (len(lines) - 1)
    version = "".join(
        _headline(x, cy - 11 + i * 30 - 15 * (len(lines) - 1), line, size) for i, line in enumerate(lines)
    )
    credits = _owner_portraits(owners, index, cy)
    for i, line in enumerate(author_lines):
        credits += text(owner_x, cy + 8 + i * 30 - 15 * (len(author_lines) - 1), line, owner_size, fill=_BODY)
    stars = float(item["stars"])
    plays = item.get("plays") or 0
    rate = (item.get("passes") or 0) / plays if plays else 0
    rate_label = f"{rate:.1%}" if plays else "—"
    combo = number(item["combo"]) + "x" if item.get("combo") else "—"
    values = (item["length"], combo, *_set_parameters(item))
    cells = []
    for i, (column_x, label) in enumerate(zip(columns, values)):
        role = "difficulty-param" if i >= 2 else "difficulty-value"
        font_size = _card_fit(label, 84 if i >= 2 else 120, 26, 17)
        cells.append(text(column_x, cy + 9, label, font_size, anchor="middle", fill=_BODY, role=role))
    return (
        f"""
<g data-role="difficulty-row">
{text(_MARGIN, cy + 7, f"{index + 1:02d}", 19, fill="#ada6b9")}
{_mode_glyph(mode, 130, cy + 11, _BODY, size=33)}
{version}
{_star_badge(stars, x, badge_y)}
{text(x + 120, badge_y + 7, f"BID {item['id']}", 20, fill=_MUTED, role="difficulty-bid")}
{credits}
{"".join(cells)}
{_headline(_RIGHT, cy - 1, rate_label, 25, anchor="end", fill=_AQUA)}
<rect data-role="pass-track" x="1590" y="{cy + 15}" width="138" height="6" rx="3" fill="#ffffff24"/>
<rect data-role="pass-progress" x="1590" y="{cy + 15}" width="{138 * min(1, max(0, rate)):.2f}" height="6" rx="3" fill="{_AQUA}"/>
<path d="M{_MARGIN} {top + height}H{_RIGHT}" stroke="#ffffff22" stroke-width="1.5"/>
</g>
""",
        height,
    )


def _set_list(payload: dict) -> tuple[str, int]:
    rows = payload["difficulties"]
    show_owners = payload["show_difficulty_owners"]
    columns = (959, 1102, 1228, 1322, 1416, 1510) if show_owners else (700, 890, 1050, 1190, 1330, 1470)
    mixed = len({d["mode"] for d in rows}) > 1
    parts = []
    top = _SET_COVER_SIZE[1]
    index = 0
    for mode, group in groupby(rows, key=lambda item: item["mode"]):
        y = top + (65 if index else 42)
        title = _RULESETS[mode][0] if mixed else "难度列表"
        parts.append(_headline(_MARGIN, y, title, 27))
        if show_owners:
            parts.append(_headline(574, y, "难度作者", 21, fill=_MUTED))
        labels = ("时长", "最大连击", *_SET_PARAMETERS[mode])
        parts.extend(_headline(x, y, name, 21, anchor="middle", fill=_MUTED) for x, name in zip(columns, labels))
        parts.append(_headline(_RIGHT, y, "通过率", 21, anchor="end", fill=_MUTED))
        top = y + 32
        parts.append(_line(top))
        for item in group:
            row, height = _set_row(item, index, top, show_owners, columns)
            parts.append(row)
            top += height
            index += 1
    return "".join(parts), top


def _set_progress(info: dict, top: int) -> tuple[str, int]:
    """Show the two ranking requirements while a set is waiting for approval."""
    hype = info["hype"]
    parts = []
    for x, label, color, (current, required) in (
        (_MARGIN, "Hype", _AQUA, (hype["current"], hype["required"])),
        (960, "提名", _ROSE, info["nomination_progress"]),
    ):
        parts.append(_headline(x, top + 65, label, 26))
        parts.append(_headline(x + 768, top + 65, f"{current} / {required}", 26, anchor="end", fill=color))
        step = (768 + 12) / required
        for i in range(required):
            fill = color if i < current else "#ffffff30"
            parts.append(
                f'<rect data-role="ranking-step" x="{x + step * i}" y="{top + 100}" width="{step - 12}" height="10" rx="5" fill="{fill}"/>'
            )
    if info.get("nominations"):
        names = info["nominations"]
        parts.append(_card_fitted(1050, top + 65, names, _card_fit(names, 536, 22, 17), 536, fill=_MUTED))
    return "".join(parts), top + 164


def _set_community(info: dict, top: int) -> tuple[str, int]:
    nominations = info.get("nominations") or "暂无"
    progress = info.get("nomination_progress")
    packs = "  ·  ".join(info.get("packs") or [])
    hype = info.get("hype") or {}
    if progress and hype.get("required") and "current" in hype and not info.get("rating_votes") and not packs:
        return _set_progress(info, top)

    parts = [_rating_summary(info, x=_MARGIN, top=top - 14)]
    if hype.get("required") and not packs:
        right = ("Hype", f"{number(hype.get('current'))} / {number(hype['required'])}")
    elif packs:
        right = ("收录谱包", packs)
    else:
        right = ("最后更新", info.get("last_updated") or "—")
    bottom = top + 208
    if progress:
        parts.append(_headline(1178, top + 62, f"{progress[0]} / {progress[1]}", 24, fill=_ROSE, anchor="end"))
    for x, width, label, value in ((670, 508, "提名", nominations), (1286, 442, *right)):
        size = _card_fit(value, width, 30, 22, font_kind=_SEMIBOLD)
        lines = _wrap_text(value, width, size, font_kind=_SEMIBOLD)
        parts.append(_headline(x, top + 62, label, 26))
        for i, line in enumerate(lines):
            y = top + (144 if len(lines) == 1 else 120) + 38 * i
            parts.append(_headline(x, y, line, size, fill=_BODY))
            bottom = max(bottom, y + 48)
    parts.append(
        f'<path d="M616 {top + 46}V{bottom - 46} M1232 {top + 46}V{bottom - 46}" stroke="{_EDGE}" stroke-width="1.5"/>'
    )
    return "".join(parts), bottom


def build_bmap_svg(payload: dict, *, external_background: bool = False) -> tuple[str, int]:
    info = payload["set"]
    rows, bottom = _set_list(payload)
    community, footer_y = _set_community(info, bottom)
    footer, height = _tag_footer(info, footer_y)
    top = _SET_COVER_SIZE[1]
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" data-font="torus" data-artwork-align="right" width="{MAP_WIDTH}" height="{height}" viewBox="0 0 {MAP_WIDTH} {height}">
<rect y="{top}" width="{MAP_WIDTH}" height="{height - top}" fill="{_STAGE}"/>
{_header_art(info.get("cover"), external_background, _SET_COVER_SIZE)}
{_masthead(info)}
{_set_identity(info)}
{_set_overview(payload)}
{rows}
{community}
{footer}
</svg>"""
    return svg, height


async def render_map_svg(payload: dict):
    cover = payload["set"].get("cover")
    svg, height = build_map_svg(payload, external_background=bool(cover))
    return await render_svg_jpeg_async(
        svg,
        width=MAP_WIDTH,
        height=height,
        quality=92,
        background_data_uri=cover,
        background_size=_COVER_SIZE,
    )


async def render_bmap_svg(payload: dict):
    cover = payload["set"].get("cover")
    svg, height = build_bmap_svg(payload, external_background=bool(cover))
    return await render_svg_jpeg_async(
        svg,
        width=MAP_WIDTH,
        height=height,
        quality=92,
        background_data_uri=cover,
        background_size=_SET_COVER_SIZE,
    )
