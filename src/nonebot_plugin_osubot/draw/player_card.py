"""Shared visual elements for the full-bleed profile and score cards."""

from __future__ import annotations

import base64
import json
from io import BytesIO
from pathlib import Path
from functools import lru_cache, partial

from PIL import Image

from .card_theme import mode_code
from . import svg_components, svg_render
from .svg_components import STAR_STOPS, image, text
from .svg_render import file_data_uri

# Use the same metrics for line breaking and the final JPEG text pass.
text_width = partial(svg_render.text_width, font_kind="torus")
fit_text = partial(svg_render.fit_text, font_kind="torus")
truncate_text = partial(svg_render.truncate_text, font_kind="torus")
fitted_text = partial(svg_components.fitted_text, font_kind="torus")
headline = partial(text, font_kind="torus-semibold")

ASSETS = Path(__file__).with_name("player_card_assets")
COUNTRIES = json.loads((ASSETS / "country-names-zh.json").read_text("utf8"))
MUTED = "#e7e6e5"
PINK = "#ff94cc"
MODES = {"STD": "标准模式", "TAIKO": "太鼓模式", "CTB": "接水果模式", "MANIA": "键盘模式"}
HIGH_STOPS = ((9, "#f6f05c"), (9.9, "#ff8068"), (10.6, "#ff4e6f"), (11.5, "#c645b8"), (12.4, "#6563de"))


def line(x, y, end):
    return f'<path d="M{x} {y}H{end}" stroke="white" stroke-opacity=".24"/>'


def frame(width, height, body, *, profile=False, has_cover=False):
    base = "" if has_cover else '<rect width="100%" height="100%" fill="#292329"/>'
    alignment = "" if profile else ' data-artwork-align="right"'
    # The profile image already contains its feathered banner. On the score
    # darken only the reading column and the bottom statistics band.
    shade = (
        ""
        if profile
        else (
            '<g data-role="score-artwork-shade"><defs><linearGradient id="side">'
            '<stop stop-color="#100f16" stop-opacity=".99"/>'
            '<stop offset=".12" stop-color="#100f16" stop-opacity=".95"/>'
            '<stop offset=".30" stop-color="#100d14" stop-opacity=".77"/>'
            '<stop offset=".45" stop-color="#100d14" stop-opacity=".47"/>'
            '<stop offset=".67" stop-color="#080609" stop-opacity=".03"/>'
            '<stop offset="1" stop-color="#080609" stop-opacity="0"/></linearGradient>'
            '<linearGradient id="band" x2="0" y2="1"><stop stop-color="black" stop-opacity=".22"/>'
            '<stop offset=".16" stop-color="black" stop-opacity="0"/>'
            f'<stop offset="{425 / height:.3f}" stop-color="black" stop-opacity="0"/>'
            f'<stop offset="{622 / height:.3f}" stop-color="#100e15" stop-opacity=".59"/>'
            '<stop offset="1" stop-color="#100e15" stop-opacity=".81"/></linearGradient></defs>'
            '<rect width="100%" height="100%" fill="url(#side)"/>'
            '<rect width="100%" height="100%" fill="url(#band)"/></g>'
        )
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" data-font="torus"{alignment} '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}">{base}{shade}{body}</svg>'
    )


def masthead(width, mode, timestamp, *, inset=52, name=None):
    code = mode_code(mode)
    y = 82 if width == 1120 else 65
    return "".join(
        (
            text(inset, y, "osu!", 42 if width == 1120 else 34, font_kind="torus-bold", fill=PINK),
            f'<path d="M{inset + 79} {y - 23}v23" stroke="white" stroke-opacity=".4"/>',
            headline(inset + 96, y - 3, f"{name or MODES.get(code, code)} · {code}", 22 if width == 1120 else 17),
            fitted_text(
                width - inset + 1,
                y - 2,
                timestamp or "",
                22 if width == 1120 else 20,
                width / 2,
                fill="#45383d",
                anchor="end",
            ),
            fitted_text(width - inset, y - 3, timestamp or "", 22 if width == 1120 else 20, width / 2, anchor="end"),
        )
    )


def supporter_hearts(x, y, level, height):
    count = min(5, max(0, int(level or 0)))
    if not count:
        return "", 0
    size = height * 0.59
    spacing = height * 0.71
    width = height * 0.78 + size + (count - 1) * spacing
    parts = [f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{height / 2}" fill="#ff69ac"/>']
    for index in range(count):
        left = x + height * 0.39 + index * spacing
        parts.append(
            f'<path transform="translate({left} {y + height * 0.21}) scale({size / 16})" fill="white" '
            'd="M8 15 C6.5 13.6 0 9.2 0 4.8 C0 0.2 5.4 -1.2 8 3.2 C10.6 -1.2 16 .2 16 4.8 C16 9.2 9.5 13.6 8 15Z"/>'
        )
    return "".join(parts), width


def level_seal(x, y, label, size):
    level = int(label) if str(label).isascii() and str(label).isdigit() else 0
    # The approved Lv.102 artwork shares the gold/pink finish of Lv.110+.
    gold_pink = ("#ffe957", "#ffe485", "#eaa2e3")
    tiers = (
        (110, gold_pink),
        (105, ("#97dcff", "#bec1ff", "#ed82ff")),
        (100, gold_pink),
        (80, ("#a8f0ef", "#83e8e7", "#52e0df")),
        (60, ("#f0e4a8", "#e9d77d", "#e0c952")),
        (40, ("#e0e0eb", "#c0c0d7", "#a3a3c2")),
        (20, ("#b88f7a", "#a17a66", "#855c47")),
        (0, ("#bab3ab", "#bab3ab", "#bab3ab")),
    )
    top, middle, bottom = next(colours for minimum, colours in tiers if level >= minimum)
    gradient = f"level-{round(x * 10)}-{round(y * 10)}"
    outline = (
        "M22.6 2.6Q25 1.2 27.4 2.6L45 12.9Q46.8 14 46.8 16.2V34.2Q46.8 36.8 44.7 38"
        "L27.2 48Q25 49.3 22.8 48L5.3 38Q3.2 36.8 3.2 34.2V16.2Q3.2 14 5 12.9Z"
    )
    font_size = fit_text(label, size * 0.75, round(size * (0.46 if size < 36 else 0.40)), 6, font_kind="torus-semibold")
    return (
        f'<defs><linearGradient id="{gradient}" x1="0%" x2="0%" y1="0%" y2="100%">'
        f'<stop stop-color="{top}"/><stop offset=".58" stop-color="{middle}"/>'
        f'<stop offset=".87" stop-color="{bottom}"/><stop offset="1" stop-color="{bottom}"/></linearGradient></defs>'
        f'<g data-role="level-seal" transform="translate({x} {y}) scale({size / 50})">'
        f'<path d="{outline}" fill="#0d1016" fill-opacity=".48" '
        'stroke="#121019" stroke-opacity=".75" stroke-width="5.2"/>'
        f'<path d="{outline}" fill="none" stroke="url(#{gradient})" stroke-width="2.25"/></g>'
        + text(
            x + size / 2,
            y + size * 0.51 + font_size * 0.34,
            label,
            font_size,
            anchor="middle",
            font_kind="torus-semibold",
        )
    )


def photo(uri, x, y, width, height, radius, key):
    rect = f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}"'
    return (
        f'<defs><clipPath id="{key}">{rect}/></clipPath></defs>'
        f'{rect} fill="#39353b"/>{image(uri, x, y, width, height, clip=key)}'
    )


@lru_cache(maxsize=256)
def flag_uri(code):
    code = str(code or "").upper()
    if len(code) != 2 or not all("A" <= ch <= "Z" for ch in code):
        return None
    x, y = (ord(code[1]) - 65) * 48, (ord(code[0]) - 65) * 36
    with Image.open(ASSETS / "flags.png") as atlas:
        flag = atlas.crop((x, y, x + 48, y + 36))
    if not flag.getbbox():
        return None
    out = BytesIO()
    flag.save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


@lru_cache(maxsize=128)
def art(key, tint=None):
    if not key.isascii() or not key.replace("-", "").isalnum():
        return None
    path = ASSETS / f"{key}.png"
    if not path.is_file():
        return None
    if tint is None:
        return file_data_uri(path)
    # Mod artwork is monochrome. Preserve its alpha on light score cards.
    with Image.open(path) as source:
        glyph = Image.new("RGBA", source.size, tint)
        glyph.putalpha(source.convert("RGBA").getchannel("A"))
        out = BytesIO()
        glyph.save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def grade(rank, x, y, width=54, fallback=None):
    key = str(rank or "").upper()
    key = {"SSH": "XH", "SS": "X"}.get(key, key)
    uri = art("grade-" + key) or fallback
    if uri:
        return image(uri, x, y, width, width / 2, contain=True)
    return text(x + width / 2, y + width * 0.38, key or "—", 16, anchor="middle")


def blend(value, stops):
    for (low, left), (high, right) in zip(stops, stops[1:]):
        if value <= high:
            t = max(0, (value - low) / (high - low))
            rgb = [
                round(((1 - t) * int(left[i : i + 2], 16) ** 2.2 + t * int(right[i : i + 2], 16) ** 2.2) ** (1 / 2.2))
                for i in (1, 3, 5)
            ]
            return "#{:02x}{:02x}{:02x}".format(*rgb)
    return stops[-1][1]


def star(value, x, y, width=80, height=28):
    try:
        rating = float(value)
    except (ValueError, TypeError):
        return ""
    fill = blend(rating, STAR_STOPS) if rating >= 0.1 else "#aaaaaa"
    ink = "#15131a" if rating < 6.5 else blend(rating, HIGH_STOPS)
    size = round(height * 0.61)
    symbol_size = round(height * 0.48)
    digits = f"{rating:.2f}"
    symbol_width = svg_render.text_width("★", symbol_size, font_kind="torus")
    digits_width = svg_render.text_width(digits, size, font_kind="torus-bold")
    left = x + (width - symbol_width - 3 - digits_width) / 2
    return (
        f'<rect aria-label="★ {digits}" data-role="star-pill" x="{x}" y="{y}" '
        f'width="{width}" height="{height}" rx="{height / 2}" fill="{fill}"/>'
        + text(left, y + height * 0.70, "★", symbol_size, fill=ink)
        + text(left + symbol_width + 3, y + height * 0.73, digits, size, fill=ink, font_kind="torus-bold")
    )


def mods_row(mods, rates, x, y, width, size=16, *, ink=None):
    """Keep acronyms and custom rates legible. Wrap unusually long combinations."""
    cursor, baseline = x, y
    parts = []
    for mod in mods:
        key = str(mod).upper()
        if key == "NM":
            continue
        label = f"{key} {rates[key]}" if rates.get(key) else key
        glyph = art("V2" if key == "SV2" else key, ink)
        indent = size + 4 if glyph else 0
        advance = indent + text_width(label, size) + 12
        if cursor > x and cursor + advance - 12 > x + width:
            cursor, baseline = x, baseline + size + 7
        parts.extend(
            (
                image(glyph, cursor, baseline - size + 2, size, size, contain=True),
                text(cursor + indent, baseline, label, size, fill=ink or "#e3dee2"),
            )
        )
        cursor += advance
    return "".join(parts), baseline - y, cursor


def metric(value, digits=0, suffix=""):
    return f"{value:,.{digits}f}{suffix}" if isinstance(value, (int, float)) else "—"


def change(x, y, value, *, anchor="start"):
    if not value:
        return ""
    label = str(value).strip("()")
    return text(
        x, y, label, 17, fill="#98e5ae" if label.startswith(("+", "↑")) else "#f5a5bb", role="delta", anchor=anchor
    )


# Diagonal ink samples from the large rank, the quieter history endpoint,
# and the small score byline respectively. Short ranks end in pink before violet.
LUSTROUS = ("#fbef78", "#faee7b", "#f9dd80", "#f7b59b", "#f185b2", "#d280d9", "#9792e7")
HISTORY_RANK = ("#fbf5e4", "#f8f1d8", "#f7ebcd", "#f6e0ac", "#eec4c2", "#edb7dc", "#dcb9ed")
COMPACT_LUSTROUS = ("#ffdb74", "#ffcd63", "#ffad72", "#fa849a", "#f17ab1")


RANK_TIERS = {
    "iron": ("#78716c", "#57534e"),
    "bronze": ("#b45309", "#7c2d12"),
    "silver": ("#94a3b8", "#64748b"),
    "gold": ("#eab308", "#b45309"),
    "platinum": ("#22d3ee", "#0891b2"),
    "rhodium": ("#4ade80", "#15803d"),
    "radiant": ("#38bdf8", "#c026d3"),
    "lustrous": (LUSTROUS[0], LUSTROUS[-1]),
    "base": ("#9ca3af", "#6b7280"),
}


def rank_colors(stats: dict) -> tuple[str, str]:
    rank = stats.get("global_rank")
    percent = stats.get("global_rank_percent")
    if rank is None or percent is None:
        return RANK_TIERS["base"]
    if int(rank) <= 100:
        return RANK_TIERS["lustrous"]
    percent = float(percent)
    tier = (
        "radiant"
        if percent < 0.0005
        else "rhodium"
        if percent < 0.0025
        else "platinum"
        if percent < 0.005
        else "gold"
        if percent < 0.025
        else "silver"
        if percent < 0.05
        else "bronze"
        if percent < 0.25
        else "iron"
        if percent < 0.5
        else "base"
    )
    return RANK_TIERS[tier]


def rank_text(x, y, value, size, stats, *, compact=False, font_kind=None, anchor="start"):
    colours = rank_colors(stats)
    if colours == RANK_TIERS["lustrous"]:
        colours = COMPACT_LUSTROUS if compact else LUSTROUS
    return svg_components.gradient_text(x, y, value, size, *colours, font_kind=font_kind, anchor=anchor)
