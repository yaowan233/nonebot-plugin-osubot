"""Shared design system for the player profile and single-score cards.

Both cards are assembled from one vocabulary: a 1440 px light stage, the same
header and footer, one focal number, then supporting metrics and detail
panels. Tokens and components that both renderers need live here; each
renderer keeps its own layout in its own module.

The native pipeline renders a single regular weight, so hierarchy is carried
by size and colour only. Colour is semantic: the mode accent identifies the
ruleset, cyan marks derived or projected values, gold marks pp, and the change
markers only ever mean direction - red for a rise, green for a fall. Every
accent has a bright fill and a deeper ink so text stays legible on white.
"""

# SVG geometry is materially clearer when markup remains on one line.
# ruff: noqa: E501

from __future__ import annotations

import base64
from functools import lru_cache
from io import BytesIO
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from .svg_components import image, star_color, text
from .svg_render import font_for_text, text_width


WIDTH = 1440
MARGIN = 40
GUTTER = 16
CONTENT = WIDTH - MARGIN * 2

# Vertical rhythm shared by both cards.
HEADER_TOP = 24
HEADER_HEIGHT = 30
HEADER_BASELINE = 44
RULE_Y = 72
BODY_TOP = 88
FOOTER_HEIGHT = 48

# Type scale.
EYEBROW = 12
LABEL = 13
BODY = 15
VALUE = 18
METRIC = 26
SUBHERO = 40
HERO = 72

RADIUS_PANEL = 16
RADIUS_CARD = 12
RADIUS_CHIP = 6

# Colour roles.
STAGE = "#f4f6fb"
SURFACE = "#ffffff"
SURFACE_MUTED = "#f1f4f9"
BORDER = "#e2e6ee"
BORDER_SOFT = "#edf0f6"
PLACEHOLDER = "#e5e7eb"
INK = "#111827"
INK_2 = "#374151"
INK_3 = "#6b7280"
SHADE = "#0f172a"
CYAN = "#0e9fb5"
CYAN_BRIGHT = "#22d3ee"
GOLD = "#f7c948"
GOLD_INK = "#a16207"
RISE = "#be123c"
FALL = "#15803d"


class Accent(NamedTuple):
    """Ruleset colour pair: `fill` for surfaces, `ink` for text and strokes."""

    fill: str
    ink: str


MODE_ACCENTS = {
    "STD": Accent("#ff6aa8", "#e0217a"),
    "TAIKO": Accent("#4db5ff", "#0a7fd6"),
    "CTB": Accent("#3ddca4", "#0a9b73"),
    "MANIA": Accent("#b197fc", "#7c3aed"),
}


def _rgb(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[index : index + 2], 16) for index in (1, 3, 5))


def mode_code(value: object) -> str:
    code = str(value or "STD").upper()
    return {"OSU": "STD", "CATCH": "CTB", "FRUITS": "CTB"}.get(code, code)


def mode_accent(value: object) -> Accent:
    return MODE_ACCENTS.get(mode_code(value), MODE_ACCENTS["STD"])


def mode_glyph(value: object, cx: float, cy: float, colour: str = "#ffffff") -> str:
    code = mode_code(value)
    ring = f'<circle cx="{cx}" cy="{cy}" r="6.5" fill="none" stroke="{colour}" stroke-width="1.5"/>'
    if code == "MANIA":
        mark = (
            f'<path d="M{cx - 3.2} {cy + 3}V{cy - 2}M{cx} {cy + 3}V{cy - 4}M{cx + 3.2} {cy + 3}V{cy - 1}" '
            f'stroke="{colour}" stroke-width="1.4" stroke-linecap="round"/>'
        )
    elif code == "TAIKO":
        mark = f'<circle cx="{cx}" cy="{cy}" r="3.2" fill="none" stroke="{colour}" stroke-width="1.4"/>'
    elif code == "CTB":
        mark = "".join(
            f'<circle cx="{cx + dx}" cy="{cy + dy}" r="1.2" fill="{colour}"/>'
            for dx, dy in ((-2.1, -2.2), (2.5, 0), (-1, 3))
        )
    else:
        mark = f'<circle cx="{cx}" cy="{cy}" r="2.2" fill="{colour}"/>'
    return f'<g data-role="mode-icon">{ring}{mark}</g>'


def mode_chip(value: object, x: float = MARGIN, y: float = HEADER_TOP) -> tuple[str, float]:
    """Gradient ruleset chip; the gradient id is unique because a card has one mode."""
    code = mode_code(value)
    accent = mode_accent(code)
    width = max(66, round(text_width(code, 13) + 40))
    svg = (
        f'<defs><linearGradient id="mode-accent" x1="0" y1="0" x2="1" y2="1">'
        f'<stop stop-color="{accent.fill}"/><stop offset="1" stop-color="{accent.ink}"/></linearGradient></defs>'
        f'<rect x="{x}" y="{y}" width="{width}" height="{HEADER_HEIGHT}" rx="8" fill="url(#mode-accent)"/>'
        f"{mode_glyph(code, x + 16, y + HEADER_HEIGHT / 2)}"
        f"{text(x + 30, y + 20, code, 13, weight=700)}"
    )
    return svg, width


def chip_width(label: str, *, size: int = EYEBROW, dot: bool = False) -> float:
    return round(text_width(label, size) + 20 + (10 if dot else 0))


def chip(
    x: float,
    y: float,
    label: str,
    *,
    colour: str = INK_2,
    size: int = EYEBROW,
    height: int = 24,
    dot: bool = False,
    solid: bool = False,
) -> tuple[str, float]:
    """Small pill label. `solid` inverts it for high-contrast emphasis."""
    width = chip_width(label, size=size, dot=dot)
    parts = [
        f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="6" fill="{colour}" '
        f'fill-opacity="{"1" if solid else ".10"}" stroke="{colour}" stroke-opacity="{"0" if solid else ".35"}"/>'
    ]
    if dot:
        parts.append(f'<circle cx="{x + 12}" cy="{y + height / 2}" r="2.5" fill="{colour}"/>')
    parts.append(
        text(
            x + 10 + (10 if dot else 0),
            y + height / 2 + size * 0.36,
            label,
            size,
            fill="#ffffff" if solid else colour,
            weight=700,
        )
    )
    return "".join(parts), width


def card_header(
    mode: object,
    title: str,
    *,
    meta: str = "",
    chips: tuple[tuple[str, str, bool], ...] = (),
) -> str:
    """Header shared by both cards: mode chip, title, status chips and a meta line."""
    chip_svg, mode_width = mode_chip(mode)
    parts = [chip_svg, text(MARGIN + mode_width + 14, HEADER_BASELINE, title, 14, fill=INK_2, weight=700)]
    right = WIDTH - MARGIN
    if meta:
        parts.append(text(right, HEADER_BASELINE, meta, LABEL, fill=INK_3, anchor="end", weight=700))
        right -= text_width(meta, LABEL) + 14
    for label, colour, dot in reversed(chips):
        if not label:
            continue
        width = chip_width(label, dot=dot)
        svg, _ = chip(right - width, HEADER_TOP + 2, label, colour=colour, dot=dot, height=26)
        parts.append(svg)
        right -= width + 10
    parts.append(f'<path d="M{MARGIN} {RULE_Y}H{WIDTH - MARGIN}" stroke="{BORDER}"/>')
    return "".join(parts)


def card_footer(y: float, left: str = "", right: str = "") -> str:
    """Hairline plus one quiet meta line on each side."""
    parts = [f'<path d="M{MARGIN} {y}H{WIDTH - MARGIN}" stroke="{BORDER_SOFT}"/>']
    if left:
        parts.append(text(MARGIN, y + 24, left, 11, fill=INK_3))
    if right:
        parts.append(text(WIDTH - MARGIN, y + 24, right, 11, fill=INK_3, anchor="end"))
    return "".join(parts)


def panel(
    x: float,
    y: float,
    width: float,
    height: float,
    *,
    fill: str = SURFACE,
    radius: int = RADIUS_PANEL,
    role: str = "",
) -> str:
    """White surface with a soft drop shadow and a hairline border."""
    role_attr = f' data-role="{role}"' if role else ""
    return (
        f'<rect x="{x}" y="{y + 3}" width="{width}" height="{height}" rx="{radius}" fill="{SHADE}" fill-opacity=".05"/>'
        f'<rect{role_attr} x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" '
        f'fill="{fill}" fill-opacity=".95" stroke="{BORDER}"/>'
    )


def section_title(
    x: float,
    y: float,
    title: str,
    *,
    accent: str,
    width: float,
    note: str = "",
    note_colour: str = "",
    summary: str = "",
) -> str:
    """Accent bar, title, optional inline note and right-aligned summary."""
    parts = [
        f'<rect x="{x}" y="{y - 12}" width="3" height="14" rx="1.5" fill="{accent}"/>',
        text(x + 11, y, title, BODY, fill=INK, weight=700),
    ]
    if note:
        parts.append(
            text(x + 11 + text_width(title, BODY) + 10, y, note, LABEL, fill=note_colour or accent, weight=700)
        )
    if summary:
        parts.append(text(x + width, y, summary, EYEBROW, fill=INK_3, anchor="end"))
    return "".join(parts)


DELTA_MARKER = 8.0
DELTA_GAP = 4.0
DELTA_PAD = 7.0


@lru_cache(maxsize=256)
def _ink_box(value: str, size: int) -> tuple[float, float, float, float]:
    """Ink bounds of `value` relative to its baseline origin."""
    return font_for_text(value, size).getbbox(value, anchor="ls")


@lru_cache(maxsize=32)
def _digit_middle(size: int) -> float:
    """Vertical centre of the digits, measured from the baseline."""
    _left, top, _right, bottom = font_for_text("0123456789", size).getbbox("0123456789", anchor="ls")
    return (top + bottom) / 2


def parse_delta(change: object) -> tuple[bool, str] | None:
    """Split a stored change marker such as `(↑3)` into (improving, magnitude)."""
    raw = str(change or "").strip().strip("()")
    if not raw:
        return None
    head, body = raw[0], raw[1:].strip()
    if head in {"↑", "+"}:
        return True, body
    if head in {"↓", "-"}:
        return False, body
    return None


def delta_width(change: object, *, size: int = EYEBROW) -> float:
    parsed = parse_delta(change)
    if parsed is None:
        return 0
    left, _top, right, _bottom = _ink_box(parsed[1], size)
    return round(right - left + DELTA_MARKER + DELTA_GAP + DELTA_PAD * 2)


def delta_chip(
    x: float,
    y: float,
    change: object,
    *,
    size: int = EYEBROW,
    anchor: str = "start",
) -> tuple[str, float]:
    """Directional change marker. `y` is the text baseline of the value it follows."""
    parsed = parse_delta(change)
    if parsed is None:
        return "", 0
    improving, magnitude = parsed
    colour = RISE if improving else FALL
    left, _top, right, _bottom = _ink_box(magnitude, size)
    ink_width = right - left
    width = delta_width(change, size=size)
    if anchor == "end":
        x -= width
    elif anchor == "middle":
        x -= width / 2
    height = size + 8
    # The baseline runs along the bottom of the digits, so a box anchored to it
    # leaves the number hugging the top edge. Centre the pill on the digits and
    # centre the arrow-plus-number group inside it, both measured from the ink
    # the renderer actually draws rather than from advance widths.
    middle = y + _digit_middle(size)
    top = middle - height / 2
    origin = x + (width - (DELTA_MARKER + DELTA_GAP + ink_width)) / 2
    marker_middle = origin + DELTA_MARKER / 2
    if improving:
        marker = (
            f'<path d="M{marker_middle} {middle - 3.5}L{marker_middle + DELTA_MARKER / 2} {middle + 3.5}'
            f'H{marker_middle - DELTA_MARKER / 2}Z" fill="{colour}"/>'
        )
    else:
        marker = (
            f'<path d="M{marker_middle} {middle + 3.5}L{marker_middle + DELTA_MARKER / 2} {middle - 3.5}'
            f'H{marker_middle - DELTA_MARKER / 2}Z" fill="{colour}"/>'
        )
    svg = (
        f'<g data-role="delta"><rect x="{x}" y="{top}" width="{width}" height="{height}" rx="{height / 2}" '
        f'fill="{colour}" fill-opacity=".12"/>{marker}'
        f"{text(origin + DELTA_MARKER + DELTA_GAP - left, y, magnitude, size, fill=colour, weight=700)}</g>"
    )
    return svg, width


def metric_block(
    x: float,
    y: float,
    label: str,
    value: object,
    *,
    size: int = METRIC,
    colour: str = INK,
    unit: str = "",
    delta: object = None,
    note: str = "",
) -> tuple[str, float]:
    """Label above value, with an optional unit, change marker and note line.

    `y` is the label baseline. The returned width lets callers chain blocks.
    """
    value = str(value)
    baseline = y + 14 + size * 0.74
    parts = [text(x, y, label, LABEL, fill=INK_3, weight=700), text(x, baseline, value, size, fill=colour, weight=700)]
    cursor = x + text_width(value, size)
    if unit:
        unit_size = max(12, round(size * 0.45))
        parts.append(text(cursor + 5, baseline, unit, unit_size, fill=colour, weight=700))
        cursor += 5 + text_width(unit, unit_size)
    if delta:
        marker, width = delta_chip(cursor + 10, baseline, delta)
        parts.append(marker)
        cursor += 10 + width
    if note:
        parts.append(text(x, baseline + 22, note, EYEBROW, fill=INK_3))
    return "".join(parts), cursor - x


def fact(x: float, y: float, label: str, value: object, *, size: int = 14) -> tuple[str, float]:
    """Inline `label value` pair used by both subject bands."""
    value = str(value)
    offset = text_width(label, size) + 8
    svg = f"{text(x, y, label, size, fill=INK_3, weight=700)}{text(x + offset, y, value, size, fill=INK_2, weight=700)}"
    return svg, offset + text_width(value, size)


def progress(x: float, y: float, width: float, height: float, ratio: float, colour: str) -> str:
    ratio = min(1.0, max(0.0, ratio))
    radius = height / 2
    return (
        f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" fill="{PLACEHOLDER}"/>'
        f'<rect x="{x}" y="{y}" width="{width * ratio:.1f}" height="{height}" rx="{radius}" fill="{colour}"/>'
    )


def star_pill(x: float, y: float, stars: object, *, height: int = 30) -> tuple[str, float]:
    """Star rating pill coloured by the osu! difficulty spectrum."""
    label = f"★ {stars}"
    value = float(stars or 0)
    width = max(76, round(text_width(label, 15) + 24))
    ink = INK if value < 6.5 else "#ffd966"
    svg = (
        f'<rect data-role="star-pill" x="{x}" y="{y}" width="{width}" height="{height}" rx="{height / 2}" fill="{star_color(value)}"/>'
        f"{text(x + width / 2, y + height / 2 + 5.5, label, 15, fill=ink, anchor='middle', weight=700)}"
    )
    return svg, width


def framed_image(
    uri: str | None,
    x: float,
    y: float,
    width: float,
    height: float,
    *,
    radius: int,
    clip_id: str,
) -> str:
    """Rounded artwork slot with a placeholder fill and a hairline frame."""
    return (
        f'<defs><clipPath id="{clip_id}"><rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}"/></clipPath></defs>'
        f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" fill="{PLACEHOLDER}"/>'
        f"{image(uri, x, y, width, height, clip=clip_id)}"
        f'<rect x="{x + 0.5}" y="{y + 0.5}" width="{width - 1}" height="{height - 1}" rx="{radius}" fill="none" stroke="{SHADE}" stroke-opacity=".14"/>'
    )


def avatar(uri: str | None, x: float, y: float, size: float, *, clip_id: str) -> str:
    """Circular avatar with a placeholder fill and a hairline ring."""
    radius = size / 2
    return (
        f'<defs><clipPath id="{clip_id}"><circle cx="{x + radius}" cy="{y + radius}" r="{radius}"/></clipPath></defs>'
        f'<circle cx="{x + radius}" cy="{y + radius}" r="{radius}" fill="{PLACEHOLDER}"/>'
        f"{image(uri, x, y, size, size, clip=clip_id)}"
        f'<circle cx="{x + radius}" cy="{y + radius}" r="{radius - 0.5}" fill="none" stroke="{SHADE}" stroke-opacity=".14"/>'
    )


def _decode_data_uri(uri: str) -> bytes:
    _header, encoded = uri.split(",", 1)
    return base64.b64decode(encoded)


@lru_cache(maxsize=8)
def _ambient(width: int, height: int, accent: str) -> bytes:
    """Cover-independent stage lighting: a white wash, two glows and fine grain.

    The wash is strongest on the left, where headline text lives, and lets the
    artwork breathe on the right. The result is static, so it is rasterized
    once per canvas size instead of making resvg repaint large gradients and
    thousands of pattern tiles for every card.
    """
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    wash_row = Image.new("RGBA", (width, 1))
    split = round(width * 0.5)
    wash_pixels = []
    for x in range(width):
        if x <= split:
            alpha = round(220 + (172 - 220) * x / max(1, split))
        else:
            alpha = round(172 + (198 - 172) * (x - split) / max(1, width - 1 - split))
        wash_pixels.append((255, 255, 255, alpha))
    wash_row.putdata(wash_pixels)
    wash = wash_row.resize((width, height), Image.Resampling.NEAREST)
    overlay.alpha_composite(wash)
    wash.close()
    wash_row.close()

    for colour, centre, size, opacity in (
        (_rgb(accent), (round(width * 0.82), round(height * 0.20)), (round(width * 0.90), round(height * 0.90)), 0.16),
        (
            _rgb(CYAN_BRIGHT),
            (round(width * 0.16), round(height * 0.82)),
            (round(width * 0.86), round(height * 0.86)),
            0.12,
        ),
    ):
        radial = ImageOps.invert(Image.radial_gradient("L"))
        # Pillow's radial gradient reaches zero only in the corners. Normalize
        # it to an inscribed ellipse so a glow pasted partly off-canvas has no
        # visible rectangular edge at the midpoint of its bounds.
        radial = radial.point(lambda value: max(0, value - 80) * 255 // 175)
        radial = radial.resize(size, Image.Resampling.BILINEAR)
        radial = radial.point(lambda value, maximum=round(255 * opacity): value * maximum // 255)
        mask = Image.new("L", (width, height), 0)
        mask.paste(radial, (centre[0] - size[0] // 2, centre[1] - size[1] // 2))
        glow = Image.new("RGBA", (width, height), (*colour, 0))
        glow.putalpha(mask)
        overlay.alpha_composite(glow)
        glow.close()
        mask.close()
        radial.close()

    grain_mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(grain_mask).point([(x, y) for y in range(1, height, 4) for x in range(1, width, 4)], fill=7)
    grain = Image.new("RGBA", (width, height), (15, 23, 42, 0))
    grain.putalpha(grain_mask)
    overlay.alpha_composite(grain)
    grain.close()
    grain_mask.close()

    raw = overlay.tobytes()
    overlay.close()
    return raw


@lru_cache(maxsize=16)
def stage_jpeg(cover_uri: str | None, width: int, height: int, accent: str) -> bytes:
    """Build the shared stage: optional artwork, lifted into a pastel wash."""
    if cover_uri:
        with Image.open(BytesIO(_decode_data_uri(cover_uri))) as source:
            background = ImageOps.fit(source.convert("RGB"), (width, height), method=Image.Resampling.BILINEAR)
        background = background.filter(ImageFilter.GaussianBlur(12))
        background = ImageEnhance.Color(background).enhance(1.5)
        background = ImageEnhance.Brightness(background).enhance(1.12)
        background = background.convert("RGBA")
    else:
        background = Image.new("RGBA", (width, height), (*_rgb(STAGE), 255))
    ambient = Image.frombytes("RGBA", (width, height), _ambient(width, height, accent))
    background.alpha_composite(ambient)
    ambient.close()
    output = BytesIO()
    flattened = background.convert("RGB")
    flattened.save(output, "JPEG", quality=84)
    flattened.close()
    background.close()
    return output.getvalue()


def stage_data_uri(cover_uri: str | None, width: int, height: int, accent: str) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(stage_jpeg(cover_uri, width, height, accent)).decode()
